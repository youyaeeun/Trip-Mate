package com.tripmate.app

import android.animation.ValueAnimator
import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.zIndex
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.UUID
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.roundToInt

private const val CaptionLimit = 120
private const val UploadPhotoSize = 1440
private const val PhotoByteLimit = 1_500_000
private val Paper = Color(0xFFFFFDF8)

@Composable
internal fun MemoryAlbum(
    model: TripModel,
    tripId: String?,
    initialMemoryId: String = "",
    onBrowseTrips: (() -> Unit)? = null,
    onOpenTrip: ((String, String) -> Unit)? = null,
) {
    var entries by remember(tripId) { mutableStateOf(emptyList<JSONObject>()) }
    var offset by remember(tripId) { mutableIntStateOf(0) }
    var nextOffset by remember(tripId) { mutableIntStateOf(-1) }
    var refresh by remember(tripId) { mutableIntStateOf(0) }
    var error by remember(tripId) { mutableStateOf("") }
    var loading by remember(tripId) { mutableStateOf(true) }
    var photoChanges by remember(tripId) { mutableStateOf(emptySet<Pair<String, String>>()) }
    var photoError by remember(tripId) { mutableStateOf("") }
    var lastMemoryId by rememberSaveable(tripId, initialMemoryId) { mutableStateOf(initialMemoryId) }
    var pendingMemoryId by remember(tripId, initialMemoryId) { mutableStateOf(lastMemoryId) }
    val pager = rememberPagerState { entries.size }
    val scope = rememberCoroutineScope()
    val animateCards = ValueAnimator.areAnimatorsEnabled()

    LaunchedEffect(tripId, offset, refresh, model.offline) {
        loading = true
        error = ""
        try {
            val loaded = if (offset == 0) mutableListOf() else entries.toMutableList()
            var pageOffset = offset
            do {
                val page = model.memories(tripId, pageOffset)
                loaded.addAll(page.objects("items"))
                nextOffset = page.optInt("next_offset", -1)
                pageOffset = nextOffset
                // Include the page containing the tapped memory when opening a travel record.
            } while (pageOffset >= 0 && pendingMemoryId.isNotBlank() &&
                loaded.none { it.text("id") == pendingMemoryId })
            entries = loaded.distinctBy { it.text("trip_id") to it.text("id") }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (failure: Exception) {
            error = failure.message ?: "추억을 불러오지 못했어요."
        } finally {
            loading = false
        }
    }

    LaunchedEffect(entries, pendingMemoryId, loading) {
        if (pendingMemoryId.isNotBlank() && !loading && error.isBlank()) {
            val index = entries.indexOfFirst { it.text("id") == pendingMemoryId }
            if (index >= 0) pager.scrollToPage(index)
            pendingMemoryId = ""
        }
    }

    LaunchedEffect(pager.settledPage, entries, nextOffset, loading, error, pendingMemoryId) {
        if (pendingMemoryId.isBlank()) {
            entries.getOrNull(pager.settledPage)?.let { lastMemoryId = it.text("id") }
            if (!loading && error.isBlank() && nextOffset >= 0 && pager.settledPage >= entries.size - 2) {
                offset = nextOffset
            }
        }
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        if (tripId != null) {
            MemoryComposer(model, tripId) { savedId ->
                pendingMemoryId = savedId
                offset = 0
                refresh++
            }
        } else if (onBrowseTrips != null) {
            FilledTonalButton(onBrowseTrips) { Text("여행 기록에서 추억 남기기") }
        }
        if (entries.isNotEmpty()) {
            val showNeighbors = entries.size > 1 || nextOffset >= 0
            HorizontalPager(
                state = pager,
                modifier = Modifier.widthIn(max = 486.dp).fillMaxWidth(),
                contentPadding = PaddingValues(horizontal = if (showNeighbors) 46.dp else 18.dp, vertical = 18.dp),
                pageSpacing = 6.dp,
                verticalAlignment = Alignment.Top,
                key = { index -> entries[index].text("trip_id") + "/" + entries[index].text("id") },
            ) { index ->
                val entry = entries[index]
                Box(Modifier.fillMaxWidth()
                    .zIndex(if (index == pager.currentPage) 1f else 0f)
                    .graphicsLayer {
                        val offsetFromCenter = (pager.currentPage - index + pager.currentPageOffsetFraction)
                            .coerceIn(-1f, 1f)
                        val distance = abs(offsetFromCenter)
                        scaleX = 1f - distance * 0.10f
                        scaleY = scaleX
                        if (animateCards) {
                            rotationY = offsetFromCenter * 21f
                            translationY = distance * 12.dp.toPx()
                            cameraDistance = 800.dp.toPx()
                        }
                    }, contentAlignment = Alignment.TopCenter) {
                    val entryTripId = entry.text("trip_id")
                    val memoryId = entry.text("id")
                    val photoKey = entryTripId to memoryId
                    MemoryCard(model, entry, onOpenTrip, sharingEnabled = photoKey !in photoChanges && !model.offline) { shared ->
                        if (photoKey !in photoChanges) {
                            photoChanges = photoChanges + photoKey
                            photoError = ""
                            scope.launch {
                                try {
                                    val result = model.shareMemory(entryTripId, memoryId, shared, entry.optInt("share_version"))
                                    entries = entries.map {
                                        if (it.text("trip_id") == entryTripId && it.text("id") == memoryId) {
                                            JSONObject(it.toString()).put("shared", result.optBoolean("shared"))
                                        } else it
                                    }
                                } catch (cancelled: CancellationException) {
                                    throw cancelled
                                } catch (failure: Exception) {
                                    photoError = failure.message ?: "사진 공유 설정을 저장하지 못했어요."
                                } finally {
                                    photoChanges = photoChanges - photoKey
                                }
                            }
                        }
                    }
                }
            }
            if (showNeighbors) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(
                        onClick = { scope.launch { pager.animateScrollToPage(pager.currentPage - 1) } },
                        enabled = pager.currentPage > 0,
                    ) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "이전 추억") }
                    Text("${pager.currentPage + 1}번째 추억", style = MaterialTheme.typography.labelLarge,
                        modifier = Modifier.padding(horizontal = 10.dp))
                    IconButton(
                        onClick = { scope.launch { pager.animateScrollToPage(pager.currentPage + 1) } },
                        enabled = pager.currentPage < entries.lastIndex,
                    ) { Icon(Icons.AutoMirrored.Filled.ArrowForward, "다음 추억") }
                }
            }
        }
        if (photoError.isNotBlank()) Text(photoError, color = MaterialTheme.colorScheme.error)
        if (loading) CircularProgressIndicator(Modifier.size(24.dp))
        if (error.isNotBlank()) {
            Text(error, color = MaterialTheme.colorScheme.error)
            TextButton({ refresh++ }) { Text("추억 다시 불러오기") }
        } else if (entries.isEmpty() && !loading) {
            Text("아직 남긴 추억이 없어요.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun MemoryComposer(model: TripModel, tripId: String, saved: (String) -> Unit) {
    var selectedUri by rememberSaveable(tripId) { mutableStateOf("") }
    var caption by rememberSaveable(tripId) { mutableStateOf("") }
    var draftId by rememberSaveable(tripId) { mutableStateOf(UUID.randomUUID().toString()) }
    var saving by remember(tripId) { mutableStateOf(false) }
    var error by remember(tripId) { mutableStateOf("") }
    var savedMessage by remember(tripId) { mutableStateOf(false) }
    val resolver = LocalContext.current.contentResolver
    val focus = LocalFocusManager.current
    val scope = rememberCoroutineScope()
    val picker = rememberLauncherForActivityResult(PickVisualMedia()) { result ->
        if (result != null) {
            selectedUri = result.toString()
            error = ""
            savedMessage = false
        }
    }
    val prepared by key(selectedUri) {
        produceState<Result<PreparedPhoto>?>(null) {
            if (selectedUri.isNotEmpty()) {
                value = try {
                    Result.success(withContext(Dispatchers.IO) { preparePhoto(resolver, Uri.parse(selectedUri)) })
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (failure: Exception) {
                    Result.failure(failure)
                }
            }
        }
    }
    val photo = prepared?.getOrNull()

    Column(Modifier.widthIn(max = 382.dp).fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        FilledTonalButton(
            onClick = { picker.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)) },
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            enabled = !saving && !model.offline,
        ) {
            Icon(painterResource(R.drawable.nav_memories), null, Modifier.size(20.dp))
            Text(if (selectedUri.isBlank()) "추억 사진 선택" else "다른 사진 선택", Modifier.padding(start = 8.dp))
        }
        if (selectedUri.isNotBlank() && prepared == null) CircularProgressIndicator(Modifier.size(22.dp))
        if (prepared?.isFailure == true) {
            Text("사진을 열 수 없어요. 다른 사진을 선택해 주세요.", color = MaterialTheme.colorScheme.error)
        }
        if (photo != null) {
            Polaroid {
                MemoryImage(photo.preview, "선택한 추억 사진")
                OutlinedTextField(
                    value = caption,
                    onValueChange = { caption = it.replace(Regex("[\\r\\n]"), " ").take(CaptionLimit) },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("한 줄 일기") },
                    placeholder = { Text("오늘 기억하고 싶은 순간") },
                    singleLine = true,
                    enabled = !saving,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
                )
            }
            Button(
                onClick = {
                    val line = caption.trim()
                    focus.clearFocus()
                    saving = true
                    error = ""
                    scope.launch {
                        try {
                            val savedId = draftId
                            model.saveMemory(tripId, savedId, line, photo.bytes)
                            caption = ""
                            selectedUri = ""
                            draftId = UUID.randomUUID().toString()
                            savedMessage = true
                            saved(savedId)
                        } catch (cancelled: CancellationException) {
                            throw cancelled
                        } catch (failure: Exception) {
                            error = failure.message ?: "추억을 저장하지 못했어요. 다시 시도해 주세요."
                        } finally {
                            saving = false
                        }
                    }
                },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                enabled = caption.isNotBlank() && !saving && !model.offline,
            ) { Text(if (saving) "저장 중…" else "추억 저장") }
            TextButton({
                selectedUri = ""
                caption = ""
                error = ""
                draftId = UUID.randomUUID().toString()
            }, enabled = !saving) { Text("작성 취소") }
        }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        if (savedMessage) Text("추억을 저장했어요.", color = MaterialTheme.colorScheme.primary)
    }
}

@Composable
private fun MemoryCard(
    model: TripModel, entry: JSONObject, openTrip: ((String, String) -> Unit)?,
    sharingEnabled: Boolean, onShare: (Boolean) -> Unit,
) {
    val tripId = entry.text("trip_id")
    val id = entry.text("id")
    val shared = entry.optBoolean("shared")
    val canSelect = entry.optInt("share_version") > 0
    var confirmSharing by rememberSaveable(tripId, id) { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    val loaded by produceState<Result<Bitmap>?>(null, id, retry) {
        value = null
        value = try {
            Result.success(decodeMemoryPhoto(model.memoryPhoto(tripId, id)))
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (failure: Exception) {
            Result.failure(failure)
        }
    }
    val destination = entry.text("destination") + " 여행"
    val cardAction = if (openTrip != null) {
        Modifier.clickable(role = Role.Button, onClickLabel = "$destination 기록 열기") { openTrip(tripId, id) }
    } else Modifier
    Polaroid(cardAction) {
        val image = loaded?.getOrNull()
        if (image != null) {
            MemoryImage(image, "$destination 추억 사진")
        } else {
            Surface(Modifier.fillMaxWidth().aspectRatio(1f), color = MaterialTheme.colorScheme.surfaceVariant) {
                Box(contentAlignment = Alignment.Center) {
                    if (loaded?.isFailure == true) {
                        TextButton({ retry++ }) { Text("사진 다시 불러오기") }
                    } else {
                        CircularProgressIndicator(Modifier.size(24.dp))
                    }
                }
            }
        }
        Text(entry.text("caption"), Modifier.padding(horizontal = 6.dp),
            color = MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.titleMedium)
        val canToggle = sharingEnabled && (canSelect || shared)
        Row(
            Modifier.fillMaxWidth().heightIn(min = 48.dp)
                .toggleable(shared, enabled = canToggle, role = Role.Checkbox) { selected ->
                    if (selected) confirmSharing = true else onShare(false)
                },
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Checkbox(shared, onCheckedChange = null, enabled = canToggle)
            Text(
                if (shared || canSelect) "추천 코스에 이 사진과 일기 공유" else "코스 확정 후 사진 공유를 선택할 수 있어요.",
                style = MaterialTheme.typography.bodySmall,
            )
        }
        if (openTrip != null) {
            Row(verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(destination, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.primary)
                Icon(Icons.AutoMirrored.Filled.ArrowForward, null, Modifier.size(16.dp),
                    tint = MaterialTheme.colorScheme.primary)
            }
        }
    }
    if (confirmSharing) {
        AlertDialog(
            onDismissRequest = { confirmSharing = false },
            title = { Text("이 사진과 일기를 공유할까요?") },
            text = {
                val whenVisible = if (entry.optBoolean("course_published")) "공유를 선택하면 바로" else "코스를 추천하면"
                Text("$whenVisible 비슷한 취향의 로그인 사용자에게 이 사진과 일기가 보여요. 사진과 일기에 개인정보가 있는지 확인해 주세요.")
            },
            confirmButton = {
                TextButton({
                    confirmSharing = false
                    onShare(true)
                }, enabled = sharingEnabled && canSelect && !shared) { Text("공유 선택") }
            },
            dismissButton = { TextButton({ confirmSharing = false }) { Text("취소") } },
        )
    }
}

@Composable
private fun Polaroid(cardAction: Modifier = Modifier, content: @Composable () -> Unit) {
    val shape = RoundedCornerShape(5.dp)
    Box(Modifier.widthIn(max = 382.dp).fillMaxWidth()) {
        Surface(
            Modifier.padding(top = 28.dp)
                .fillMaxWidth()
                .shadow(13.dp, shape, clip = false, ambientColor = Color(0xFF524036), spotColor = Color(0xFF281D17))
                .then(cardAction),
            shape = shape, color = Paper, border = BorderStroke(1.dp, Color(0xFFE3DCD0)),
        ) {
            Column(Modifier.padding(start = 12.dp, end = 12.dp, top = 14.dp, bottom = 26.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)) { content() }
        }
        WoodenClip(Modifier.align(Alignment.TopCenter))
    }
}

@Composable
private fun WoodenClip(modifier: Modifier) {
    Canvas(modifier.size(width = 19.dp, height = 44.dp).graphicsLayer { rotationZ = -7f }) {
        val w = size.width
        val h = size.height
        val corner = CornerRadius(2.dp.toPx())
        drawRoundRect(Color(0x51361F12), Offset(w * 0.17f, h * 0.07f),
            Size(w * 0.77f, h * 0.91f), corner)
        drawRoundRect(
            Brush.horizontalGradient(listOf(Color(0xFFC18A56), Color(0xFF8C5530)), endX = w),
            Offset(w * 0.10f, h * 0.04f), Size(w * 0.76f, h * 0.90f), corner,
        )
        drawRoundRect(
            Brush.horizontalGradient(listOf(Color(0xFFE5B57F), Color(0xFFC28C57), Color(0xFFA2683B)), endX = w),
            Offset(w * 0.19f, 0f), Size(w * 0.57f, h * 0.90f), corner,
        )
        drawLine(Color(0x60915E38), Offset(w * 0.29f, h * 0.10f), Offset(w * 0.34f, h * 0.82f), 1.dp.toPx())
        drawLine(Color(0x75F3CCA0), Offset(w * 0.51f, h * 0.08f), Offset(w * 0.48f, h * 0.79f), 1.dp.toPx())
        drawLine(Color(0xFF695C50), Offset(w * 0.20f, h * 0.52f), Offset(w * 0.74f, h * 0.52f),
            2.5.dp.toPx(), cap = StrokeCap.Round)
        drawLine(Color(0xFFC5BEB3), Offset(w * 0.21f, h * 0.50f), Offset(w * 0.72f, h * 0.50f),
            1.dp.toPx(), cap = StrokeCap.Round)
    }
}

@Composable
internal fun MemoryImage(image: Bitmap, description: String) {
    var expanded by rememberSaveable { mutableStateOf(false) }
    val bitmap = remember(image) { image.asImageBitmap() }
    Image(
        bitmap, description,
        Modifier.fillMaxWidth().aspectRatio(1f)
            .clickable(role = Role.Button, onClickLabel = "사진 크게 보기") { expanded = true },
        contentScale = ContentScale.Crop,
    )
    if (expanded) {
        Dialog(
            onDismissRequest = { expanded = false },
            properties = DialogProperties(usePlatformDefaultWidth = false),
        ) {
            Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                Column(Modifier.fillMaxSize()) {
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
                        horizontalArrangement = Arrangement.End,
                    ) {
                        TextButton(onClick = { expanded = false }, modifier = Modifier.heightIn(min = 48.dp)) {
                            Text("닫기")
                        }
                    }
                    Image(
                        bitmap, description,
                        Modifier.fillMaxWidth().weight(1f).padding(bottom = 12.dp),
                        contentScale = ContentScale.Fit,
                    )
                }
            }
        }
    }
}

internal suspend fun decodeMemoryPhoto(bytes: ByteArray): Bitmap = withContext(Dispatchers.IO) {
    val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, size)
    val display = BitmapFactory.Options().apply {
        inSampleSize = 1
        while (max(size.outWidth, size.outHeight) / inSampleSize > UploadPhotoSize) inSampleSize *= 2
    }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, display) ?: throw IOException()
}

private data class PreparedPhoto(val preview: Bitmap, val bytes: ByteArray)

private fun preparePhoto(resolver: ContentResolver, uri: Uri): PreparedPhoto {
    val bitmap = if (Build.VERSION.SDK_INT >= 28) {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(resolver, uri)) { decoder, info, _ ->
            val largest = max(info.size.width, info.size.height)
            if (largest > UploadPhotoSize) {
                val scale = UploadPhotoSize.toFloat() / largest
                decoder.setTargetSize((info.size.width * scale).roundToInt().coerceAtLeast(1),
                    (info.size.height * scale).roundToInt().coerceAtLeast(1))
            }
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        }
    } else {
        decodeLegacyPhoto(resolver, uri)
    }
    val buffer = ByteArrayOutputStream()
    bitmap.compress(Bitmap.CompressFormat.JPEG, 86, buffer)
    if (buffer.size() > PhotoByteLimit) {
        buffer.reset()
        bitmap.compress(Bitmap.CompressFormat.JPEG, 68, buffer)
    }
    if (buffer.size() == 0 || buffer.size() > PhotoByteLimit) throw IOException("사진을 읽을 수 없어요.")
    return PreparedPhoto(bitmap, buffer.toByteArray())
}

private fun decodeLegacyPhoto(resolver: ContentResolver, uri: Uri): Bitmap {
    val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, size) }
    if (size.outWidth <= 0 || size.outHeight <= 0) throw IOException()
    val options = BitmapFactory.Options().apply {
        inSampleSize = 1
        while (max(size.outWidth, size.outHeight) / inSampleSize > UploadPhotoSize) inSampleSize *= 2
    }
    val bitmap = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) } ?: throw IOException()
    val orientation = resolver.openInputStream(uri)?.use {
        try {
            ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } catch (_: IOException) {
            ExifInterface.ORIENTATION_NORMAL
        }
    }
    val transform = Matrix().apply {
        when (orientation) {
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> setScale(-1f, 1f)
            ExifInterface.ORIENTATION_ROTATE_180 -> setRotate(180f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> setScale(1f, -1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> { setRotate(90f); postScale(-1f, 1f) }
            ExifInterface.ORIENTATION_ROTATE_90 -> setRotate(90f)
            ExifInterface.ORIENTATION_TRANSVERSE -> { setRotate(-90f); postScale(-1f, 1f) }
            ExifInterface.ORIENTATION_ROTATE_270 -> setRotate(-90f)
        }
    }
    return if (transform.isIdentity) bitmap else Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, transform, true)
}
