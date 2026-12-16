package com.tripmate.app

import android.os.SystemClock
import android.util.Log
import okhttp3.ConnectionPool
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.ResponseBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.SocketTimeoutException
import java.util.concurrent.TimeUnit

internal class ApiError(val code: Int, message: String) : Exception(message)
internal class RequestTimeout(cause: IOException) : IOException("서버 응답이 늦어지고 있어요. 잠시 후 다시 보내 주세요.", cause)

internal fun JSONObject.text(name: String): String =
    if (isNull(name)) "" else optString(name)

internal fun JSONObject.objects(name: String): List<JSONObject> =
    optJSONArray(name)?.objects().orEmpty()

internal fun JSONArray.objects(): List<JSONObject> =
    (0 until length()).mapNotNull { optJSONObject(it) }

internal fun json(vararg values: Pair<String, Any>): JSONObject =
    JSONObject().apply { values.forEach { (key, value) -> put(key, value) } }

internal class TripApi(private val token: String) {
    fun obj(path: String, body: JSONObject? = null, method: String = if (body == null) "GET" else "POST") =
        JSONObject(request(path, method, body) { it?.string().orEmpty() }.ifBlank { "{}" })

    fun list(path: String): List<JSONObject> =
        JSONArray(request(path, "GET", null) { it?.string().orEmpty() }).objects()

    fun photo(path: String): ByteArray = request(path, "GET", null, "image/jpeg") { body ->
        body?.source()?.let { source ->
            if (source.request(1_500_001)) throw IOException("추억 사진 용량을 확인해 주세요.")
            source.readByteArray()
        } ?: throw IOException("추억 사진을 불러오지 못했어요.")
    }

    private fun <T> request(
        path: String, method: String, body: JSONObject?, accept: String = "application/json",
        decode: (ResponseBody?) -> T,
    ): T {
        val request = Request.Builder().url(BuildConfig.API_URL.trimEnd('/') + path)
            .header("Accept", accept)
            .method(method, body?.toString()?.toRequestBody("application/json; charset=utf-8".toMediaType()))
        if (token.isNotBlank()) request.header("Authorization", "Bearer $token")
        val isPlanningChat = path == "/trip-requirements/conversation"
        val started = SystemClock.elapsedRealtime()
        try {
            val transport = when {
                isPlanningChat -> chatClient
                method == "GET" -> readClient
                else -> client
            }
            transport.newCall(request.build()).execute().use { response ->
                if (response.isSuccessful) return decode(response.body)
                val content = response.body?.string().orEmpty()
                val detail = runCatching { JSONObject(content).opt("detail") }.getOrNull()
                val message = when (detail) {
                    is JSONArray -> detail.objects().joinToString("\n") { entry ->
                        listOf(entry.text("field"), entry.text("message")).filter(String::isNotBlank)
                            .joinToString(" · ")
                    }
                    is String -> detail
                    else -> "서버 요청에 실패했습니다. (HTTP " + response.code + ")"
                }
                throw ApiError(response.code, message)
            }
        } catch (error: IOException) {
            if (BuildConfig.DEBUG) {
                val operation = when {
                    isPlanningChat -> "planning-chat"
                    method == "POST" && path.endsWith("/replan-drafts") -> "course-change-chat"
                    else -> method
                }
                Log.w("TripApi", "$operation failed after ${SystemClock.elapsedRealtime() - started}ms: ${error.javaClass.simpleName}")
            }
            if (error is SocketTimeoutException) throw RequestTimeout(error)
            throw IOException("서버 연결을 확인해 주세요. " + BuildConfig.API_URL, error)
        }
    }

    companion object {
        private val client = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(125, TimeUnit.SECONDS).followRedirects(false).retryOnConnectionFailure(false).build()
        private val readClient = client.newBuilder().retryOnConnectionFailure(true).build()
        // The planning conversation reads conditions and preferences without saving a trip.
        private val chatClient = client.newBuilder()
            .connectionPool(ConnectionPool(0, 1, TimeUnit.SECONDS))
            .retryOnConnectionFailure(true).build()
    }
}
