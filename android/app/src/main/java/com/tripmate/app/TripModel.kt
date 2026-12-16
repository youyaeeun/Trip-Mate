package com.tripmate.app

import android.app.Application
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

internal data class SavedTrip(val trip: JSONObject, val version: JSONObject?)
internal data class DeparturePoint(val lat: Double, val lon: Double)
internal data class PlanningTurn(val request: String, val reply: String)

internal class TripModel(application: Application) : AndroidViewModel(application) {
    private val storage = application.getSharedPreferences("trip-mate", 0)
    private var token = storage.getString("token", "").orEmpty()
    var email by mutableStateOf(storage.getString("email", "").orEmpty())
        private set
    var nickname by mutableStateOf(storage.getString("profile:$email", null))
        private set
    var trips by mutableStateOf(emptyList<SavedTrip>())
        private set
    var active by mutableStateOf<SavedTrip?>(null)
        private set
    var planningTurns by mutableStateOf(emptyList<PlanningTurn>())
        private set
    var planningReply by mutableStateOf<JSONObject?>(null)
        private set
    private var planningCourseId by mutableStateOf<String?>(null)
    val planningCourse: SavedTrip?
        get() = planningCourseId?.let { id -> trips.firstOrNull { it.trip.text("id") == id } }
    var planningPreferencesSaved by mutableStateOf(false)
        private set
    var forecast by mutableStateOf<JSONObject?>(null)
        private set
    var weatherLoading by mutableStateOf(false)
        private set
    private var weatherJob: Job? = null
    var courseDate by mutableStateOf("")
        private set
    var courseTurns by mutableStateOf(emptyList<PlanningTurn>())
        private set
    var draft by mutableStateOf<JSONObject?>(null)
        private set
    var replacement by mutableStateOf<JSONObject?>(null)
        private set
    var history by mutableStateOf(emptyList<JSONObject>())
        private set
    var preview by mutableStateOf<JSONObject?>(null)
        private set
    var busy by mutableStateOf(false)
        private set
    var offline by mutableStateOf(false)
        private set
    var error by mutableStateOf("")
        private set
    var progress by mutableStateOf("")
        private set

    init {
        if (email.isNotBlank()) {
            trips = readCache()
            refresh()
        }
    }

    private fun execute(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        error = ""
        viewModelScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                if (failure is ApiError && failure.code == 401 && email.isNotBlank()) clearSession()
                if (failure is IOException && failure !is RequestTimeout && email.isNotBlank()) offline = true
                error = failure.message ?: "요청을 완료하지 못했습니다."
            } finally {
                progress = ""
                busy = false
            }
        }
    }

    private suspend fun <T> remote(action: TripApi.() -> T): T {
        val api = TripApi(token)
        val result = withContext(Dispatchers.IO) { api.action() }
        offline = false
        return result
    }

    private fun readCache(): List<SavedTrip> = runCatching {
        JSONArray(storage.getString("cache:$email", "[]")).objects().mapNotNull { entry ->
            entry.optJSONObject("trip")?.let { SavedTrip(it, entry.optJSONObject("version")) }
        }
    }.getOrDefault(emptyList())

    private fun cache() {
        val data = JSONArray()
        trips.forEach { saved ->
            saved.version?.let { data.put(json("trip" to saved.trip, "version" to it)) }
        }
        storage.edit().putString("cache:$email", data.toString()).apply()
    }

    private fun update(saved: SavedTrip) {
        val id = saved.trip.text("id")
        trips = listOf(saved) + trips.filter { it.trip.text("id") != id }
        active = saved
        cache()
    }

    private suspend fun loadTrips() {
        val cached = trips.associateBy { it.trip.text("id") }
        trips = remote { list("/trips") }.map { trip -> SavedTrip(trip, cached[trip.text("id")]?.version) }
        cache()
    }

    fun authenticate(address: String, password: String, register: Boolean) = execute {
        val endpoint = if (register) "/auth/register" else "/auth/login"
        val result = remote { obj(endpoint, json("email" to address.trim(), "password" to password)) }
        token = result.getString("token")
        email = result.getString("email")
        storage.edit().putString("token", token).putString("email", email).apply()
        applyNickname(result.text("nickname"))
        trips = readCache()
        loadTrips()
    }

    fun signOut() = execute {
        try {
            remote { obj("/auth/logout", json()) }
        } catch (_: IOException) {
            // A disconnected device can still clear its local session.
        } finally {
            clearSession()
        }
    }

    private fun clearSession() {
        token = ""
        email = ""
        nickname = null
        trips = emptyList()
        active = null
        clearPlanning()
        weatherJob?.cancel()
        forecast = null
        draft = null
        replacement = null
        history = emptyList()
        preview = null
        offline = false
        storage.edit().remove("token").remove("email").apply()
    }

    fun refresh() = execute {
        applyNickname(remote { obj("/me/profile") }.text("nickname"))
        loadTrips()
    }

    fun saveNickname(value: String) = execute {
        val result = remote { obj("/me/profile", json("nickname" to value), method = "PUT") }
        applyNickname(result.text("nickname"))
    }

    private fun applyNickname(value: String) {
        nickname = value
        storage.edit().putString("profile:$email", value).apply()
    }

    fun sendPlanningMessage(text: String, sent: () -> Unit = {}) = execute {
        val previous = planningReply
        val response = remote {
            obj("/trip-requirements/conversation", json(
                "text" to text.trim(),
                "confirmed" to (previous?.optJSONObject("fields") ?: JSONObject()),
                "previous_reply" to previous?.text("reply").orEmpty(),
            ))
        }
        planningReply = response
        planningPreferencesSaved = false
        planningTurns = planningTurns + PlanningTurn(text.trim(), response.getString("reply"))
        sent()
    }

    fun savePlanningPreferences() = execute {
        val offer = planningReply?.optJSONObject("preference_offer") ?: return@execute
        if (offer.length() == 0 || planningPreferencesSaved) return@execute
        progress = "여행 취향을 저장하고 있어요…"
        remote { obj("/me/travel-preferences", offer, method = "PATCH") }
        planningPreferencesSaved = true
    }

    fun clearPlanning() {
        courseDate = ""
        courseTurns = emptyList()
        draft = null
        planningCourseId = null
        planningReply = null
        planningTurns = emptyList()
        planningPreferencesSaved = false
        error = ""
    }

    fun create(conditions: JSONObject) = execute {
        val trip = remote { obj("/trips", conditions) }
        update(SavedTrip(trip, null))
        planningCourseId = trip.text("id")
        forecast = null
        draft = null
        replacement = null
        history = emptyList()
        preview = null
        generate(trip.text("id"))
    }

    fun retryPlanningCourse() = execute {
        planningCourseId?.let { generate(it) }
    }

    fun retry() = execute {
        active?.trip?.text("id")?.let { generate(it) }
    }

    private suspend fun generate(id: String) {
        progress = "생성 준비 중"
        val runId = remote { obj("/trips/$id/generation-runs", json()) }.text("id")
        repeat(160) {
            val run = remote { obj("/trips/$id/runs/$runId") }
            when (run.text("stage")) {
                "done" -> {
                    loadTrip(id)
                    return
                }
                "failed" -> error(run.text("error"))
                "searching" -> progress = "장소 후보를 찾는 중"
                "planning" -> progress = "이동시간을 조회하고 일정을 구성하는 중"
                "validating" -> progress = "운영시간·도보·예산을 검증하는 중"
            }
            delay(750)
        }
        error("서버가 아직 생성 중입니다. 잠시 후 일정을 다시 열어 주세요.")
    }

    fun deleteTrip(id: String) = execute {
        try {
            remote { obj("/trips/$id", method = "DELETE") }
        } catch (failure: ApiError) {
            if (failure.code != 404) throw failure
            offline = false
        }
        trips = trips.filter { it.trip.text("id") != id }
        if (planningCourseId == id) clearPlanning()
        if (active?.trip?.text("id") == id) {
            active = null
            weatherJob?.cancel()
            forecast = null
            replacement = null
            history = emptyList()
            preview = null
        }
        cache()
    }

    fun open(saved: SavedTrip) {
        active = saved
        weatherJob?.cancel()
        forecast = null
        replacement = null
        history = emptyList()
        preview = null
        execute { loadTrip(saved.trip.text("id")) }
    }

    private suspend fun loadTrip(id: String) {
        val trip = remote { obj("/trips/$id") }
        val number = trip.optInt("current_version")
        val cached = trips.firstOrNull { it.trip.text("id") == id }?.version
        val version = when {
            number == 0 -> null
            cached?.optInt("number") == number -> cached
            else -> remote { obj("/trips/$id/versions/$number") }
        }
        update(SavedTrip(trip, version))
    }

    suspend fun recommendations(): JSONObject = recommendationRequest("/recommendations")

    suspend fun recommendedCourse(id: String): JSONObject = recommendationRequest("/recommendations/$id")

    suspend fun recommendationStatus(tripId: String): JSONObject =
        recommendationRequest("/trips/$tripId/recommendation")

    suspend fun confirmCourse(tripId: String, version: Int): JSONObject =
        recommendationRequest("/trips/$tripId/recommendation/confirmation", json("version" to version))

    suspend fun cancelCourseConfirmation(tripId: String, version: Int): JSONObject {
        val api = TripApi(token)
        return withContext(Dispatchers.IO) {
            api.obj("/trips/$tripId/recommendation/confirmation?version=$version", method = "DELETE")
        }
    }

    suspend fun publishCourse(tripId: String, version: Int, published: Boolean): JSONObject =
        recommendationRequest("/trips/$tripId/recommendation", json("version" to version, "published" to published))

    suspend fun shareMemory(tripId: String, id: String, shared: Boolean, confirmedVersion: Int): JSONObject {
        val body = json("shared" to shared)
        if (shared) body.put("confirmed_version", confirmedVersion)
        return recommendationRequest("/trips/$tripId/memories/$id/sharing", body)
    }

    suspend fun recommendedPhoto(courseId: String, photoId: String): ByteArray {
        val api = TripApi(token)
        return withContext(Dispatchers.IO) { api.photo("/recommendations/$courseId/photos/$photoId") }
    }

    private suspend fun recommendationRequest(path: String, body: JSONObject? = null): JSONObject {
        val api = TripApi(token)
        return withContext(Dispatchers.IO) { api.obj(path, body, method = if (body == null) "GET" else "PUT") }
    }

    suspend fun memories(tripId: String?, offset: Int): JSONObject {
        val api = TripApi(token)
        val trip = if (tripId == null) "" else "&trip_id=" + android.net.Uri.encode(tripId)
        return withContext(Dispatchers.IO) { api.obj("/memories?offset=$offset$trip") }
    }

    suspend fun memoryPhoto(tripId: String, id: String): ByteArray {
        val api = TripApi(token)
        return withContext(Dispatchers.IO) { api.photo("/trips/$tripId/memories/$id/photo") }
    }

    suspend fun saveMemory(tripId: String, id: String, caption: String, photo: ByteArray) {
        val api = TripApi(token)
        withContext(Dispatchers.IO) {
            val data = json("caption" to caption, "photo" to android.util.Base64.encodeToString(photo, android.util.Base64.NO_WRAP))
            api.obj("/trips/$tripId/memories/$id", data, method = "PUT")
        }
    }

    suspend fun mapRoutes(id: String, version: Int, day: String): JSONObject {
        val api = TripApi(token)
        return withContext(Dispatchers.IO) { api.obj("/trips/$id/versions/$version/route-map?day=$day") }
    }

    fun weather(id: String, day: String) {
        weatherJob?.cancel()
        forecast = null
        weatherLoading = true
        weatherJob = viewModelScope.launch {
            try {
                val api = TripApi(token)
                forecast = withContext(Dispatchers.IO) { api.obj("/trips/$id/weather?day=$day") }
                    .put("date", day)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                forecast = json("date" to day, "status" to "unavailable")
            } finally {
                if (isActive) weatherLoading = false
            }
        }
    }

    fun startCourseChat(saved: SavedTrip, day: String) {
        if (planningCourseId != saved.trip.text("id")) clearPlanning()
        planningCourseId = saved.trip.text("id")
        if (trips.none { it.trip.text("id") == planningCourseId }) update(saved)
        selectCourseDate(day)
    }

    fun selectCourseDate(day: String) {
        if (day == courseDate) return
        courseDate = day
        dismissDraft()
    }

    fun replan(day: String, request: String, startingPlace: String, point: DeparturePoint?, sent: () -> Unit) = execute {
        val id = planningCourse?.trip?.text("id") ?: return@execute
        progress = "변경할 일정을 살펴보고 있어요…"
        val body = json("day" to day, "request" to request, "starting_place" to startingPlace.trim().take(150))
        if (point != null) body.put("starting_point", json("lat" to point.lat, "lon" to point.lon))
        draft = remote { obj("/trips/$id/replan-drafts", body) }
        courseTurns = courseTurns + PlanningTurn(request, "이렇게 바꿔볼까요?")
        sent()
    }

    fun dismissDraft() {
        draft = null
    }

    fun confirm() = execute {
        val saved = planningCourse ?: return@execute
        val draftId = draft?.text("id") ?: return@execute
        confirmDraft(saved, draftId)
        draft = null
        courseTurns = courseTurns + PlanningTurn("", "바뀐 일정으로 저장했어요.")
    }

    fun suggestReplacement(itemId: String, excluded: List<String>) = execute {
        val saved = active ?: return@execute
        val version = saved.version?.optInt("number") ?: return@execute
        val id = saved.trip.text("id")
        replacement = null
        replacement = remote {
            obj("/trips/$id/items/$itemId/replacement-drafts",
                json("base_version" to version, "excluded_place_ids" to JSONArray(excluded)))
        }
    }

    fun dismissReplacement() {
        replacement = null
    }

    fun confirmReplacement(confirmed: () -> Unit) = execute {
        val saved = active ?: return@execute
        val draftId = replacement?.text("id") ?: return@execute
        confirmDraft(saved, draftId)
        replacement = null
        confirmed()
    }

    private suspend fun confirmDraft(saved: SavedTrip, draftId: String) {
        val id = saved.trip.text("id")
        val version = remote { obj("/trips/$id/replan-drafts/$draftId/confirm", json()) }
        applyVersion(saved, version)
    }

    fun versions() = execute {
        val id = active?.trip?.text("id") ?: return@execute
        history = remote { list("/trips/$id/versions") }
        preview = null
    }

    fun preview(number: Int) = execute {
        val id = active?.trip?.text("id") ?: return@execute
        preview = remote { obj("/trips/$id/versions/$number") }
    }

    fun restore(number: Int) = execute {
        val saved = active ?: return@execute
        val id = saved.trip.text("id")
        val version = remote { obj("/trips/$id/versions/$number/restore", json()) }
        applyVersion(saved, version)
        preview = null
        history = remote { list("/trips/$id/versions") }
    }

    fun mark(item: JSONObject, complete: Boolean, locked: Boolean) = execute {
        val saved = active ?: return@execute
        val id = saved.trip.text("id")
        val itemId = item.text("id")
        val number = saved.version?.optInt("number") ?: return@execute
        val version = remote {
            obj("/trips/$id/items/$itemId", json("completed" to complete, "locked" to locked,
                "base_version" to number), "PATCH")
        }
        applyVersion(saved, version)
    }

    private fun applyVersion(saved: SavedTrip, version: JSONObject) {
        val trip = JSONObject(saved.trip.toString()).put("current_version", version.optInt("number"))
        update(SavedTrip(trip, version))
    }
}
