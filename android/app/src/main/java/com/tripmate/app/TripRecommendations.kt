package com.tripmate.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

@Composable
internal fun CourseShareControls(model: TripModel, tripId: String, version: Int, editable: Boolean) {
    var status by remember(tripId, version) { mutableStateOf<JSONObject?>(null) }
    var refresh by remember(tripId, version) { mutableIntStateOf(0) }
    var pending by remember(tripId, version) { mutableStateOf(false) }
    var error by remember(tripId, version) { mutableStateOf("") }
    var showShareDialog by rememberSaveable(tripId, version) { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(tripId, version, model.offline, refresh) {
        try {
            status = model.recommendationStatus(tripId)
            error = ""
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (failure: Exception) {
            error = failure.message ?: "코스 확정 상태를 불러오지 못했어요."
        }
    }

    fun save(action: suspend () -> JSONObject) {
        pending = true
        error = ""
        scope.launch {
            try {
                status = action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: Exception) {
                error = failure.message ?: "코스 설정을 저장하지 못했어요."
            } finally {
                pending = false
            }
        }
    }

    val confirmedVersion = status?.optInt("confirmed_version", 0) ?: 0
    val confirmed = confirmedVersion == version
    val published = status?.optBoolean("published") == true
    Surface(shape = MaterialTheme.shapes.large, color = MaterialTheme.colorScheme.surfaceContainerLow) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (editable && status == null && error.isBlank()) CircularProgressIndicator()
            if (status != null) {
                if (confirmed) {
                    Text(if (published) "다른 여행자에게 추천 중" else "코스 확정 완료",
                        style = MaterialTheme.typography.titleMedium)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button({ showShareDialog = true }, enabled = editable && !pending && !published) {
                            Text("추천하기")
                        }
                        OutlinedButton({ save { model.publishCourse(tripId, version, false) } },
                            enabled = editable && !pending) { Text("추천 안 함") }
                    }
                    Text("추억에서 사진을 한 장씩 선택할 수 있어요. 추천을 끄면 사진 공유 선택도 해제돼요.",
                        style = MaterialTheme.typography.bodySmall)
                } else {
                    if (published) {
                        Text("새 코스를 확정하면 이전 추천이 종료되고 사진 공유 선택이 해제돼요.",
                            style = MaterialTheme.typography.bodySmall)
                        TextButton({ save { model.publishCourse(tripId, version, false) } },
                            enabled = editable && !pending) { Text("추천 안 함") }
                    }
                    Button({ save { model.confirmCourse(tripId, version) } }, enabled = editable && !pending) {
                        Text("코스 전체 확정")
                    }
                }
                if (confirmedVersion > 0 && !published) {
                    TextButton({ save { model.cancelCourseConfirmation(tripId, confirmedVersion) } },
                        enabled = editable && !pending) { Text("코스 확정 취소") }
                }
            }
            if (error.isNotBlank()) {
                Text(error, color = MaterialTheme.colorScheme.error)
                if (status == null) TextButton({ refresh++ }) { Text("다시 불러오기") }
            }
        }
    }

    if (showShareDialog) {
        AlertDialog(
            onDismissRequest = { showShareDialog = false },
            title = { Text("이 코스를 추천할까요?") },
            text = { Text("비슷한 취향의 로그인 사용자에게 닉네임, 목적지, 방문 순서와 직접 공유를 선택한 사진·일기가 보여요.") },
            confirmButton = {
                TextButton({
                    showShareDialog = false
                    save { model.publishCourse(tripId, version, true) }
                }, enabled = editable && !pending && confirmed) { Text("추천하기") }
            },
            dismissButton = { TextButton({ showShareDialog = false }) { Text("취소") } },
        )
    }
}

private data class RecommendationExample(
    val id: String, val destination: String, val nickname: String,
    val stops: List<String>, val photo: Int, val caption: String,
) {
    fun summary() = json("id" to id, "destination" to destination, "nickname" to nickname)

    fun detail(): JSONObject {
        val visits = JSONArray(stops.map { json("name" to it) })
        return summary()
            .put("days", JSONArray().put(json("visits" to visits)))
            .put("photos", JSONArray().put(json("id" to id, "caption" to caption)))
    }
}

private val recommendationExamples = listOf(
    RecommendationExample("example-busan", "부산 해변 산책", "바다산책",
        listOf("해운대 블루라인파크 미포정거장", "청사포 다릿돌전망대", "송정해수욕장"),
        R.drawable.home_busan, "파란 해변열차를 타고 여유롭게 바다를 바라봤어요."),
    RecommendationExample("example-gyeongju", "경주 저녁 산책", "노을수집",
        listOf("계림", "월정교", "동궁과 월지"),
        R.drawable.home_gyeongju_palace, "연못에 비친 저녁 하늘이 오래 기억에 남았어요."),
)

@Composable
internal fun RecommendationFeed(model: TripModel) {
    var courseId by rememberSaveable { mutableStateOf("") }
    var refresh by remember { mutableIntStateOf(0) }
    val example = recommendationExamples.firstOrNull { it.id == courseId }
    var data by remember(courseId) { mutableStateOf(example?.detail()) }
    var error by remember(courseId) { mutableStateOf("") }
    BackHandler(courseId.isNotEmpty()) { courseId = "" }
    LaunchedEffect(courseId, refresh, model.offline) {
        error = ""
        if (example != null) return@LaunchedEffect
        try {
            data = if (courseId.isBlank()) model.recommendations() else model.recommendedCourse(courseId)
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (failure: Exception) {
            data = null
            error = failure.message ?: "추천 코스를 불러오지 못했어요."
        }
    }
    if (courseId.isNotEmpty()) TextButton({ courseId = "" }) { Text("추천 목록으로") }
    if (error.isNotBlank()) {
        Text(error, color = MaterialTheme.colorScheme.error)
        TextButton({ refresh++ }) { Text("다시 불러오기") }
    }
    val response = data
    if (courseId.isNotBlank()) {
        if (response != null) RecommendedCourse(model, courseId, response, example)
        else if (error.isBlank()) CircularProgressIndicator()
        return
    }
    if (response == null && error.isBlank()) CircularProgressIndicator()
    val courses = response?.objects("items").orEmpty()
    if (courses.isNotEmpty()) {
        Text("나와 비슷한 여행 스타일", style = MaterialTheme.typography.headlineSmall)
        courses.forEach { course -> RecommendationCard(course) { courseId = course.text("id") } }
    } else if (response?.optBoolean("has_style") == false) {
        Text("여행 계획에서 ‘다음 여행에도 기억하기’를 선택하면 취향에 맞는 코스를 볼 수 있어요.")
    }
    Text("시연용 코스", style = MaterialTheme.typography.headlineSmall)
    recommendationExamples.forEach { sample -> RecommendationCard(sample.summary()) { courseId = sample.id } }
}

@Composable
private fun RecommendationCard(course: JSONObject, open: () -> Unit) {
    Surface(
        onClick = open,
        modifier = Modifier.fillMaxWidth(),
        shape = MaterialTheme.shapes.large,
        color = MaterialTheme.colorScheme.surfaceContainerLow,
    ) {
        Row(Modifier.padding(16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(course.text("destination") + " 코스", style = MaterialTheme.typography.titleMedium)
                Text(course.text("nickname"), color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall)
            }
            Text("코스 보기", color = MaterialTheme.colorScheme.primary)
        }
    }
}

@Composable
private fun RecommendedCourse(model: TripModel, courseId: String, data: JSONObject, example: RecommendationExample?) {
    Text(data.text("destination") + " 코스", style = MaterialTheme.typography.headlineSmall)
    val author = data.text("nickname")
    Text(if (example == null) author else "시연용 코스 · $author", color = MaterialTheme.colorScheme.onSurfaceVariant)
    data.objects("days").forEachIndexed { index, day ->
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("${index + 1}일차", style = MaterialTheme.typography.titleMedium)
            day.objects("visits").forEachIndexed { stop, visit ->
                Text("${stop + 1}. ${visit.text("name")}")
            }
        }
    }
    val photos = data.objects("photos")
    if (photos.isNotEmpty()) {
        Text("함께 공유한 추억", style = MaterialTheme.typography.titleLarge)
        val pager = rememberPagerState { photos.size }
        HorizontalPager(state = pager, modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) { index ->
            val photo = photos[index]
            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                val resources = LocalContext.current.resources
                val bitmap by produceState<Bitmap?>(null, courseId, photo.text("id")) {
                    value = try {
                        if (example == null) decodeMemoryPhoto(model.recommendedPhoto(courseId, photo.text("id")))
                        else withContext(Dispatchers.IO) { BitmapFactory.decodeResource(resources, example.photo) }
                    } catch (cancelled: CancellationException) {
                        throw cancelled
                    } catch (_: Exception) {
                        null
                    }
                }
                bitmap?.let { MemoryImage(it, "공유된 추억 사진") }
                Text(photo.text("caption"), style = MaterialTheme.typography.bodyLarge)
            }
        }
        if (photos.size > 1) Text("${pager.currentPage + 1} / ${photos.size}", style = MaterialTheme.typography.labelLarge)
    }
}
