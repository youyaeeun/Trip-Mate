package com.tripmate.app

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

internal enum class TripSection(val label: String, val icon: Int) {
    Home("홈", R.drawable.nav_home),
    Plan("여행 계획", R.drawable.nav_plan),
    Records("여행 기록", R.drawable.nav_records),
    Recommendations("추천", R.drawable.nav_recommendations),
    Memories("추억", R.drawable.nav_memories),
    Settings("설정", R.drawable.nav_settings),
}

@Composable
internal fun TripMateNavigation(section: TripSection, onSelect: (TripSection) -> Unit) {
    val colors = MaterialTheme.colorScheme
    Box(
        Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) {
        Surface(
            modifier = Modifier.widthIn(max = 520.dp).fillMaxWidth(),
            shape = MaterialTheme.shapes.extraLarge,
            color = colors.surface,
            border = BorderStroke(1.dp, colors.outlineVariant),
            shadowElevation = 5.dp,
        ) {
            Row(Modifier.selectableGroup().padding(horizontal = 6.dp, vertical = 4.dp)) {
                TripSection.entries.forEach { item ->
                    val selected = item == section
                    Column(
                        Modifier.weight(1f).heightIn(min = 66.dp).clip(MaterialTheme.shapes.large)
                            .selectable(selected = selected, role = Role.Tab, onClick = { onSelect(item) })
                            .padding(vertical = 3.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterVertically),
                    ) {
                        Surface(
                            modifier = Modifier.size(36.dp),
                            shape = CircleShape,
                            color = if (selected) colors.primary else colors.surface,
                            contentColor = if (selected) colors.onPrimary else colors.onSurfaceVariant,
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(painterResource(item.icon), contentDescription = null, modifier = Modifier.size(19.dp))
                            }
                        }
                        Text(
                            item.label, textAlign = TextAlign.Center,
                            style = MaterialTheme.typography.labelSmall,
                            color = if (selected) colors.primary else colors.onSurfaceVariant,
                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                        )
                    }
                }
            }
        }
    }
}

internal enum class HomePhoto(val resource: Int, val destination: String, val description: String) {
    JirisanWater(R.drawable.home_jirisan_water, "지리산", "지리산 산자락과 푸른 연못"),
    JirisanAutumn(R.drawable.home_jirisan_autumn, "지리산", "지리산의 단풍과 돌담"),
    Gyeongju(R.drawable.home_gyeongju, "경주", "물 위에 건물과 하늘이 비치는 경주 풍경"),
    GyeongjuPalace(R.drawable.home_gyeongju_palace, "경주", "노을 진 하늘과 전각이 연못에 비치는 경주 풍경"),
    Busan(R.drawable.home_busan, "부산", "선로를 달리는 파란 부산 해변열차"),
    Gangneung(R.drawable.home_gangneung, "강릉", "바위 너머 푸른 강릉 바다와 멀리 보이는 등대"),
    Seoraksan(R.drawable.home_seoraksan, "설악산", "단풍이 물든 설악산 암봉과 계곡의 다리"),
    Naejangsan(R.drawable.home_naejangsan, "내장산", "내장산의 가을 숲을 지나는 케이블카"),
    Namaehang(R.drawable.home_namaehang, "남애항", "남애항의 바위 해안과 푸른 바다"),
    Jujeongol(R.drawable.home_jujeongol, "주전골", "바위와 나무다리 아래로 맑은 물이 흐르는 주전골 계곡"),
}

@Composable
internal fun HomePhotoBanner(photo: HomePhoto) {
    BoxWithConstraints(Modifier.fillMaxWidth().clip(MaterialTheme.shapes.extraLarge)) {
        val photoHeight = (maxWidth * 0.64f).coerceIn(180.dp, 300.dp)
        Image(
            painter = painterResource(photo.resource), contentDescription = photo.description,
            modifier = Modifier.fillMaxWidth().size(width = maxWidth, height = photoHeight),
            contentScale = ContentScale.Crop,
        )
        Surface(
            Modifier.align(Alignment.BottomStart).padding(12.dp),
            color = MaterialTheme.colorScheme.surface, shape = CircleShape,
        ) {
            Text(photo.destination, Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
                style = MaterialTheme.typography.labelMedium)
        }
    }
}

@Composable
internal fun TripMateLogin(model: TripModel, modifier: Modifier, status: @Composable () -> Unit) {
    var email by rememberSaveable { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var register by rememberSaveable { mutableStateOf(false) }
    val emailFocus = remember { FocusRequester() }
    val passwordFocus = remember { FocusRequester() }
    val focus = LocalFocusManager.current
    var submitted by remember { mutableStateOf(false) }
    val emailInvalid = submitted && email.isBlank()
    val passwordInvalid = submitted && password.length < 8
    val actionLabel = if (register) "계정 만들기" else "로그인"
    val colors = MaterialTheme.colorScheme

    fun submit() {
        if (model.busy) return
        submitted = true
        when {
            email.isBlank() -> emailFocus.requestFocus()
            password.length < 8 -> passwordFocus.requestFocus()
            else -> {
                focus.clearFocus()
                model.authenticate(email, password, register)
            }
        }
    }

    BoxWithConstraints(modifier, contentAlignment = Alignment.TopCenter) {
        val viewportHeight = maxHeight
        Column(
            Modifier.widthIn(max = 440.dp).fillMaxWidth().verticalScroll(rememberScrollState())
                .heightIn(min = viewportHeight).padding(horizontal = 28.dp, vertical = 28.dp),
            verticalArrangement = Arrangement.spacedBy(28.dp, Alignment.CenterVertically),
        ) {
            Column(
                Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Surface(Modifier.size(68.dp), color = colors.primaryContainer, shape = MaterialTheme.shapes.large) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(painterResource(R.drawable.login_airplane), contentDescription = null,
                            modifier = Modifier.size(36.dp), tint = colors.primary)
                    }
                }
                Text("Trip Mate", style = MaterialTheme.typography.titleLarge, color = colors.onSurface)
            }
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(if (register) "계정 만들기" else "반갑습니다", Modifier.semantics { heading() },
                    style = MaterialTheme.typography.headlineMedium)
                Text(if (register) "계정을 만들고 나만의 여행 일정을 저장하세요." else "여행을 계획하고, 저장한 일정을 다시 만나보세요.",
                    color = colors.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
                status()
                OutlinedTextField(
                    email, { email = it }, Modifier.fillMaxWidth().focusRequester(emailFocus),
                    label = { Text("이메일") }, singleLine = true, isError = emailInvalid,
                    supportingText = if (emailInvalid) ({ Text("이메일을 입력해 주세요.") }) else null,
                    shape = MaterialTheme.shapes.medium,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
                    keyboardActions = KeyboardActions(onNext = { passwordFocus.requestFocus() }),
                )
                OutlinedTextField(
                    password, { password = it }, Modifier.fillMaxWidth().focusRequester(passwordFocus),
                    label = { Text("비밀번호") }, singleLine = true, shape = MaterialTheme.shapes.medium,
                    visualTransformation = PasswordVisualTransformation(),
                    isError = passwordInvalid,
                    supportingText = if (register || passwordInvalid) ({ Text("8자 이상 입력해 주세요.") }) else null,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { submit() }),
                )
                Button(::submit, Modifier.fillMaxWidth().heightIn(min = 52.dp),
                    shape = MaterialTheme.shapes.medium, enabled = !model.busy) { Text(actionLabel) }
                TextButton({
                    focus.clearFocus()
                    password = ""
                    submitted = false
                    register = !register
                }, Modifier.align(Alignment.CenterHorizontally), enabled = !model.busy) {
                    Text(if (register) "로그인으로 돌아가기" else "회원가입")
                }
            }
        }
    }
}
