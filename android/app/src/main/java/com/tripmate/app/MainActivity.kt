package com.tripmate.app

import android.Manifest
import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.content.Intent
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.SystemClock
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.lifecycle.viewmodel.compose.viewModel
import org.json.JSONArray
import org.json.JSONObject
import java.text.NumberFormat
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.util.Locale

private val labels = linkedMapOf("food" to "맛집", "cafe" to "카페", "sight" to "관광")
private val money = NumberFormat.getIntegerInstance(Locale.KOREA)
private fun won(value: Int) = money.format(value) + "원"
private fun clock(minutes: Int) = "%02d:%02d".format(Locale.ROOT, minutes / 60, minutes % 60)
private fun distanceText(meters: Int) =
    if (meters < 1000) "${meters}m" else "%.1fkm".format(Locale.KOREA, meters / 1000.0)
private fun today() = LocalDate.now(ZoneId.of("Asia/Seoul"))

class MainActivity : ComponentActivity() {
    private var homePhotoIndex by mutableIntStateOf(0)
    private var advancePhotoOnResume = true

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState != null) {
            homePhotoIndex = savedInstanceState.getInt("home_photo_index")
            advancePhotoOnResume = savedInstanceState.getBoolean("advance_home_photo")
        }
        val lightBars = SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT)
        enableEdgeToEdge(statusBarStyle = lightBars, navigationBarStyle = lightBars)
        setContent {
            TripMateTheme {
                TripMate(viewModel(), HomePhoto.entries[homePhotoIndex])
            }
        }
    }

    override fun onResume() {
        super.onResume()
        if (advancePhotoOnResume) {
            val preferences = getSharedPreferences("trip-mate-appearance", MODE_PRIVATE)
            val count = HomePhoto.entries.size
            val next = preferences.getInt("next_home_photo", 0).mod(count)
            homePhotoIndex = next
            preferences.edit().putInt("next_home_photo", (next + 1) % count).apply()
            advancePhotoOnResume = false
        }
    }

    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
        advancePhotoOnResume = true
    }

    override fun onStop() {
        super.onStop()
        if (!isChangingConfigurations) advancePhotoOnResume = true
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("home_photo_index", homePhotoIndex)
        outState.putBoolean("advance_home_photo", advancePhotoOnResume)
        super.onSaveInstanceState(outState)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TripMate(model: TripModel, homePhoto: HomePhoto) {
    var section by rememberSaveable(model.email) { mutableStateOf(TripSection.Home) }
    var tripOpen by rememberSaveable(model.email) { mutableStateOf(false) }
    var requestedPlace by rememberSaveable(model.email) { mutableStateOf("") }
    var requestedMemory by rememberSaveable(model.email) { mutableStateOf("") }
    val signedIn = model.email.isNotBlank()
    val needsProfile = signedIn && model.nickname.isNullOrBlank() && !model.offline
    val active = model.active
    val showingTrip = tripOpen && active != null
    val sectionState = rememberSaveableStateHolder()
    val colors = MaterialTheme.colorScheme

    fun startTrip() {
        section = TripSection.Plan
    }

    fun openTrip(trip: SavedTrip, place: String = "", memory: String = "") {
        if (model.busy) return
        requestedPlace = place
        requestedMemory = memory
        model.open(trip)
        tripOpen = true
    }

    BackHandler(signedIn && !needsProfile && (showingTrip || section != TripSection.Home)) {
        if (showingTrip) {
            if (!model.busy) tripOpen = false
        } else {
            section = TripSection.Home
        }
    }
    Scaffold(
        containerColor = colors.background,
        topBar = {
            if (signedIn) TopAppBar(
                title = {
                    Text(when {
                        needsProfile -> "프로필 설정"
                        showingTrip -> "여행 상세"
                        section == TripSection.Home -> "Trip Mate"
                        else -> section.label
                    }, style = MaterialTheme.typography.titleLarge)
                },
                navigationIcon = {
                    if (showingTrip && !needsProfile) IconButton({ tripOpen = false }, enabled = !model.busy) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "뒤로")
                    }
                },
                actions = {
                    if (!needsProfile && !showingTrip && section == TripSection.Records) {
                        IconButton(model::refresh, enabled = !model.busy) {
                            Icon(Icons.Filled.Refresh, contentDescription = "여행 기록 새로고침")
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = colors.background),
            )
        },
        bottomBar = {
            if (signedIn && !needsProfile && !showingTrip) TripMateNavigation(section) { section = it }
        },
    ) { insets ->
        Column(Modifier.fillMaxSize().padding(insets).consumeWindowInsets(insets).imePadding(),
            horizontalAlignment = Alignment.CenterHorizontally) {
            if (model.busy && (showingTrip || section != TripSection.Plan)) {
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
            val content = Modifier.widthIn(max = 720.dp).fillMaxWidth().weight(1f)
            if (!signedIn) {
                TripMateLogin(model, content) { StatusBanners(model) }
            } else if (needsProfile) {
                Column(content.verticalScroll(rememberScrollState()).padding(20.dp),
                    verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    StatusBanners(model)
                    if (model.nickname == null && model.busy) {
                        Text("프로필을 불러오고 있어요.")
                    } else {
                        Title("어떤 이름으로 여행할까요?")
                        NicknameForm(model, firstSetup = true)
                        TextButton(model::signOut, enabled = !model.busy) { Text("로그아웃") }
                    }
                }
            } else {
                val contentKey = when {
                    showingTrip -> active.trip.text("id")
                    section == TripSection.Plan -> "${model.email}:plan"
                    section == TripSection.Records -> "${model.email}:records"
                    else -> "${model.email}:$section"
                }
                // Each destination gets its own layout nodes while keeping its saved UI state.
                key(contentKey) {
                    sectionState.SaveableStateProvider(contentKey) {
                        when {
                            !showingTrip && section == TripSection.Plan -> Box(content) {
                                NewTrip(model) { trip, place -> openTrip(trip, place) }
                            }
                            !showingTrip && section == TripSection.Records ->
                                TravelRecords(model, content, ::startTrip) { openTrip(it) }
                            else -> Column(
                                content.verticalScroll(rememberScrollState())
                                    .padding(horizontal = 20.dp, vertical = 12.dp),
                                verticalArrangement = Arrangement.spacedBy(16.dp),
                            ) {
                                StatusBanners(model)
                                when {
                                    showingTrip -> TripScreen(model, active, requestedPlace, { requestedPlace = "" },
                                        requestedMemory) { date ->
                                        model.startCourseChat(active, date)
                                        section = TripSection.Plan
                                        tripOpen = false
                                    }
                                    section == TripSection.Recommendations -> RecommendationFeed(model)
                                    section == TripSection.Memories -> MemoryAlbum(model, tripId = null,
                                        onBrowseTrips = { section = TripSection.Records },
                                        onOpenTrip = { id, memory ->
                                            val trip = model.trips.firstOrNull { it.trip.text("id") == id }
                                                ?: SavedTrip(json("id" to id), null)
                                            openTrip(trip, memory = memory)
                                        })
                                    section == TripSection.Settings -> Settings(model)
                                    else -> Home(model, homePhoto, ::startTrip) { openTrip(it) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun StatusBanners(model: TripModel) {
    if (model.offline) {
        Banner("오프라인 · 이 기기에 저장된 확정 일정을 열 수 있어요.")
        TextButton(model::refresh, enabled = !model.busy) { Text("서버 연결 다시 확인") }
    }
    if (model.error.isNotBlank()) Banner(model.error, error = true)
}

@Composable
private fun Title(text: String, description: String = "") {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
        if (description.isNotBlank()) Text(description, style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
}

@Composable
private fun Banner(message: String, error: Boolean = false) {
    val colors = MaterialTheme.colorScheme
    Surface(
        modifier = Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
        color = if (error) colors.errorContainer else colors.surfaceVariant,
        shape = MaterialTheme.shapes.medium,
    ) {
        Text(message, Modifier.padding(14.dp), style = MaterialTheme.typography.bodyMedium,
            color = if (error) colors.onErrorContainer else colors.onSurfaceVariant)
    }
}

@Composable
private fun Panel(content: @Composable ColumnScope.() -> Unit) {
    Surface(Modifier.fillMaxWidth(), color = MaterialTheme.colorScheme.surface,
        shape = MaterialTheme.shapes.large) {
        Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit,
                  type: KeyboardType = KeyboardType.Text, multiline: Boolean = false) {
    OutlinedTextField(value, onChange, modifier = Modifier.fillMaxWidth(),
        shape = MaterialTheme.shapes.medium, label = { Text(label) }, singleLine = !multiline,
        minLines = if (multiline) 3 else 1, keyboardOptions = KeyboardOptions(keyboardType = type),
        visualTransformation = if (type == KeyboardType.Password) PasswordVisualTransformation() else VisualTransformation.None)
}

@Composable
private fun Settings(model: TripModel) {
    SectionTitle("프로필")
    Panel { NicknameForm(model) }
    OutlinedButton(model::signOut, enabled = !model.busy) { Text("로그아웃") }
}

@Composable
private fun NicknameForm(model: TripModel, firstSetup: Boolean = false) {
    var draft by rememberSaveable(model.email, model.nickname) { mutableStateOf(model.nickname.orEmpty()) }
    val nickname = draft.trim()
    val valid = nickname.isNotEmpty() && nickname.codePointCount(0, nickname.length) <= 20 && '@' !in nickname
    OutlinedTextField(
        value = draft,
        onValueChange = { draft = it },
        label = { Text("닉네임") },
        supportingText = {
            Text(if (!valid && nickname.isNotEmpty()) "이메일 주소 없이 20자 이내로 입력해 주세요."
                 else "추천 코스에는 이 닉네임이 표시돼요.")
        },
        singleLine = true,
        isError = nickname.isNotEmpty() && !valid,
        enabled = !model.busy,
        modifier = Modifier.fillMaxWidth(),
    )
    Button({ model.saveNickname(nickname) },
        enabled = valid && nickname != model.nickname && !model.busy) {
        Text(if (firstSetup) "닉네임 설정 완료" else "닉네임 저장")
    }
}

@Composable
private fun Home(model: TripModel, photo: HomePhoto, newTrip: () -> Unit, open: (SavedTrip) -> Unit) {
    val currentDate = today()
    val nextTrip = model.trips.asSequence().mapNotNull { saved ->
        val end = saved.trip.optJSONObject("conditions")?.text("end_date").orEmpty()
        val date = runCatching { LocalDate.parse(end) }.getOrNull() ?: return@mapNotNull null
        saved.takeIf { !date.isBefore(currentDate) }
    }.minByOrNull { it.trip.optJSONObject("conditions")?.text("start_date").orEmpty() }
    val featured = nextTrip ?: model.trips.firstOrNull()

    HomePhotoBanner(photo)
    Title("어디로 떠나볼까요?", "목적지와 날짜를 알려주세요. 여행 일정을 함께 짜 볼까요?")
    Button(newTrip, Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = MaterialTheme.shapes.medium,
        enabled = !model.busy && !model.offline) {
        Icon(Icons.Filled.Add, contentDescription = null)
        Text("새 여행 시작", Modifier.padding(start = 8.dp))
    }
    if (featured != null) {
        SectionTitle(if (nextTrip != null) "다가오는 여행" else "최근 여행")
        SavedTripRow(featured, !model.busy) { open(featured) }
    }
}

@Composable
private fun TravelRecords(model: TripModel, modifier: Modifier, newTrip: () -> Unit, open: (SavedTrip) -> Unit) {
    var selectedYear by rememberSaveable { mutableStateOf("all") }
    var deleteId by rememberSaveable { mutableStateOf<String?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    val years = model.trips.mapNotNull {
        it.trip.optJSONObject("conditions")?.text("start_date")?.take(4)?.takeIf(String::isNotBlank)
    }.distinct().sortedDescending()
    val filtered = model.trips.filter { saved ->
        val conditions = saved.trip.optJSONObject("conditions") ?: JSONObject()
        (selectedYear == "all" || conditions.text("start_date").startsWith(selectedYear)) &&
            conditions.text("destination").contains(query.trim(), ignoreCase = true)
    }
    LazyColumn(modifier, contentPadding = PaddingValues(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                StatusBanners(model)
                if (model.trips.isNotEmpty()) {
                    OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true,
                        shape = MaterialTheme.shapes.medium, label = { Text("여행 지역 검색") },
                        leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) })
                    Pick(linkedMapOf("all" to "모든 연도") + years.associateWith { it + "년" },
                        { it == selectedYear }, { selectedYear = it })
                }
            }
        }
        if (model.trips.isEmpty() && !model.busy) item {
            Panel {
                SectionTitle("저장된 여행이 없어요")
                Text("여행을 만들면 이곳에서 일정과 변경 기록을 볼 수 있어요.")
                if (!model.offline) TextButton(newTrip) { Text("새 여행 시작") }
            }
        }
        if (model.trips.isNotEmpty() && filtered.isEmpty()) item {
            Panel {
                SectionTitle("검색 결과가 없어요")
                TextButton({ selectedYear = "all"; query = "" }) { Text("검색 조건 지우기") }
            }
        }
        items(filtered, key = { it.trip.text("id") }) { saved ->
            SavedTripRow(saved, !model.busy, onDelete = { deleteId = saved.trip.text("id") }) { open(saved) }
        }
    }
    model.trips.firstOrNull { it.trip.text("id") == deleteId }?.let { saved ->
        val conditions = saved.trip.optJSONObject("conditions") ?: JSONObject()
        val destination = conditions.text("destination").ifBlank { "여행" }
        AlertDialog(
            onDismissRequest = { deleteId = null },
            title = { Text("여행 기록을 삭제할까요?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(listOf(destination, tripDates(conditions)).filter(String::isNotBlank).joinToString(" · "))
                    Text("저장된 일정, 변경 기록, 추억이 함께 삭제되며 복구할 수 없어요.")
                }
            },
            confirmButton = {
                TextButton({
                    deleteId = null
                    model.deleteTrip(saved.trip.text("id"))
                }, enabled = !model.busy) {
                    Text("삭제", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton({ deleteId = null }) { Text("취소") } },
        )
    }
}

private fun tripDates(conditions: JSONObject) =
    listOf(conditions.text("start_date"), conditions.text("end_date"))
        .filter(String::isNotBlank).distinct().joinToString(" – ")

@Composable
private fun SavedTripRow(saved: SavedTrip, enabled: Boolean, onDelete: (() -> Unit)? = null, open: () -> Unit) {
    val conditions = saved.trip.optJSONObject("conditions") ?: JSONObject()
    val dates = tripDates(conditions)
    val destination = conditions.text("destination").ifBlank { "여행" }
    val version = saved.trip.optInt("current_version")
    var showMenu by remember { mutableStateOf(false) }
    Surface(onClick = open, enabled = enabled, shape = MaterialTheme.shapes.large,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        color = MaterialTheme.colorScheme.surface) {
        ListItem(
            headlineContent = { Text(destination, style = MaterialTheme.typography.titleMedium) },
            supportingContent = {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    if (dates.isNotBlank()) Text(dates)
                    val status = if (version == 0) "일정 미확정" else "버전 $version"
                    Text("${conditions.optInt("people")}명 · $status", style = MaterialTheme.typography.bodySmall)
                }
            },
            trailingContent = {
                if (onDelete == null) {
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null)
                } else {
                    Box {
                        IconButton({ showMenu = true }, enabled = enabled) {
                            Icon(Icons.Filled.MoreVert, contentDescription = "$destination 여행 기록 옵션")
                        }
                        DropdownMenu(showMenu, onDismissRequest = { showMenu = false }) {
                            DropdownMenuItem(
                                text = { Text("여행 기록 삭제", color = MaterialTheme.colorScheme.error) },
                                enabled = enabled,
                                onClick = { showMenu = false; onDelete() },
                            )
                        }
                    }
                }
            },
            colors = ListItemDefaults.colors(containerColor = Color.Transparent),
        )
    }
}

@Composable
private fun NewTrip(model: TripModel, open: (SavedTrip, String) -> Unit) {
    var request by rememberSaveable { mutableStateOf("") }
    var editing by rememberSaveable { mutableStateOf(false) }
    val turns = model.planningTurns
    val latest = model.planningReply
    val proposal = latest?.optJSONObject("proposal")
    val preferenceOffer = latest?.optJSONObject("preference_offer")?.let(::preferenceSummary).orEmpty()
    val timeline = rememberLazyListState()
    val course = model.planningCourse
    val courseReady = course?.version != null
    val courseDays = course?.version?.optJSONObject("plan")?.objects("days").orEmpty()
    val courseDate = model.courseDate.ifBlank { courseDays.firstOrNull()?.text("date").orEmpty() }
    var changeRequest by rememberSaveable(course?.trip?.text("id")) { mutableStateOf("") }
    var departureOptions by rememberSaveable(course?.trip?.text("id"), courseDate) { mutableStateOf(false) }
    var courseOrigin by rememberSaveable(course?.trip?.text("id"), courseDate) { mutableStateOf("") }
    var coursePoint by remember(course?.trip?.text("id"), courseDate) { mutableStateOf<DeparturePoint?>(null) }

    if (editing && proposal != null && course == null) {
        BackHandler { if (!model.busy) editing = false }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TextButton({ editing = false }, enabled = !model.busy) { Text("대화로 돌아가기") }
            if (model.error.isNotBlank()) Banner(model.error, error = true)
            ConditionForm(proposal, !model.busy) {
                editing = false
                model.create(it)
            }
        }
        return
    }

    LaunchedEffect(turns.size, course?.trip?.text("id"), courseReady, model.courseTurns.size, model.draft) {
        if (course != null && timeline.layoutInfo.totalItemsCount > 0) {
            timeline.scrollToItem(timeline.layoutInfo.totalItemsCount - 1)
        } else if (turns.isNotEmpty()) timeline.scrollToItem(turns.size)
    }
    Column(Modifier.fillMaxSize()) {
        LazyColumn(
            state = timeline,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    PlanningBubble("이번엔 어디로 떠나볼까요? 가고 싶은 곳부터 얘기해 주세요.")
                    if (turns.isEmpty()) {
                        PlanningSuggestions(listOf("부산으로 여행 가고 싶어", "무료 산책·관광만", "어디로 갈지 추천해 줘"), model)
                    }
                }
            }
            items(turns) { turn ->
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    PlanningBubble(turn.request, isUser = true)
                    PlanningBubble(turn.reply)
                }
            }
            if (course != null) {
                if (courseReady) {
                    planningCourseItems(course, !model.busy, open)
                    items(model.courseTurns) { turn ->
                        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            if (turn.request.isNotBlank()) PlanningBubble(turn.request, isUser = true)
                            PlanningBubble(turn.reply)
                        }
                    }
                    model.draft?.let { draft ->
                        item {
                            Panel {
                                PlanDay("변경 전", draft.getJSONObject("before"), courseDate)
                                PlanDay("변경 후", draft.getJSONObject("after"), courseDate)
                                Button(model::confirm, Modifier.fillMaxWidth().heightIn(min = 52.dp),
                                    enabled = !model.busy && !model.offline) { Text("변경안 확정") }
                                TextButton(model::dismissDraft, enabled = !model.busy) { Text("계속 대화하기") }
                            }
                        }
                    }
                    if (model.draft == null && courseDays.size > 1) item {
                        Pick(courseDays.mapIndexed { index, entry ->
                            entry.text("date") to "${index + 1}일차 · ${entry.text("date").substringAfter('-').replace('-', '.')}"
                        }.toMap(), { it == courseDate }) { if (!model.busy) model.selectCourseDate(it) }
                    }
                    if (model.draft == null) item {
                        TextButton({ departureOptions = !departureOptions }, enabled = !model.busy) {
                            Text(if (departureOptions) "출발 지점 접기" else "출발 지점 지정")
                        }
                        if (departureOptions) Panel {
                            Field("변경 일정의 출발 지점", courseOrigin, { courseOrigin = it; coursePoint = null })
                            LocationPicker(!model.busy, coursePoint != null) {
                                coursePoint = it
                                courseOrigin = ""
                            }
                        }
                    }
                } else item {
                    Panel {
                        Text(if (model.busy) model.progress.ifBlank { "방문 순서를 정리하고 있어요." } else "추천 코스를 다시 요청할 수 있어요.",
                            Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                        if (!model.busy) TextButton(model::retryPlanningCourse, enabled = !model.offline) {
                            Text("추천 코스 다시 요청")
                        }
                    }
                }
                return@LazyColumn
            }
            latest?.text("warning")?.takeIf(String::isNotBlank)?.let { warning ->
                item { Banner(warning) }
            }
            latest?.optJSONArray("suggestions")?.let { values ->
                if (values.length() > 0) item {
                    PlanningSuggestions((0 until values.length()).map { values.getString(it) }, model)
                }
            }
            if (preferenceOffer.isNotBlank()) item {
                Panel {
                    Text("다음에도 이 취향을 반영할까요?", style = MaterialTheme.typography.titleMedium)
                    Text(preferenceOffer)
                    if (model.planningPreferencesSaved) {
                        Text("다음 여행에 적용할 취향을 저장했어요.")
                    } else {
                        OutlinedButton(model::savePlanningPreferences, enabled = !model.busy) {
                            Text("다음 여행에도 기억하기")
                        }
                    }
                }
            }
            if (proposal != null) item {
                val confirmed = latest?.optJSONObject("fields") ?: JSONObject()
                PlanningProposal(proposal, confirmed, !model.busy && !model.offline, { editing = true }) { model.create(proposal) }
            }
        }
        HorizontalDivider()
        Surface(color = MaterialTheme.colorScheme.surface) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) composer@{
                StatusBanners(model)
                if (course != null) {
                    TextButton({
                        request = ""
                        model.clearPlanning()
                    }, enabled = !model.busy) { Text("새 여행 상담") }
                    if (!courseReady || model.draft != null) return@composer
                }
                if (model.busy) Text(model.progress.ifBlank { "여행 조건을 정리하고 있어요…" },
                    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                    style = MaterialTheme.typography.labelMedium)
                val message = if (courseReady) changeRequest else request
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(message, {
                        if (it.length <= (if (courseReady) 500 else 2000)) {
                            if (courseReady) changeRequest = it else request = it
                        }
                    }, shape = MaterialTheme.shapes.large, modifier = Modifier.weight(1f),
                        label = { Text(if (courseReady) "일정 변경 요청" else "여행 조건 또는 답변") }, maxLines = 3)
                    Button({
                        if (courseReady) model.replan(courseDate, message, courseOrigin, coursePoint) {
                            if (changeRequest == message) changeRequest = ""
                            departureOptions = false
                            courseOrigin = ""
                            coursePoint = null
                        } else model.sendPlanningMessage(message) { if (request == message) request = "" }
                    }, enabled = message.isNotBlank() && !model.busy && !model.offline) { Text("보내기") }
                }
            }
        }
    }
}

private fun LazyListScope.planningCourseItems(course: SavedTrip, enabled: Boolean, open: (SavedTrip, String) -> Unit) {
    val days = course.version?.optJSONObject("plan")?.objects("days").orEmpty()
    item { PlanningBubble("이 순서로 다녀오면 좋아요.") }
    course.version?.optJSONObject("plan")?.optJSONObject("luggage_storage")?.let { luggage ->
        item { LuggageSuggestion(luggage) }
    }
    days.forEachIndexed { index, day ->
        item { SectionTitle("${index + 1}일차 · ${day.text("date")}") }
        itemsIndexed(withRouteOrigins(day.objects("items"),
            course.trip.optJSONObject("conditions")?.text("accommodation").orEmpty())) { order, item ->
            val place = item.getJSONObject("place")
            VisitRow(order + 1, place.text("name"), itemSummary(item), enabled) { open(course, item.text("id")) }
        }
    }
    item {
        Button({ open(course, "") }, Modifier.fillMaxWidth(), enabled = enabled) { Text("내 코스와 지도 보기") }
    }
}

@Composable
private fun PlanningBubble(message: String, isUser: Boolean = false) {
    val colors = MaterialTheme.colorScheme
    if (isUser) {
        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
            Text(message, Modifier.widthIn(max = 300.dp)
                .background(colors.primaryContainer, MaterialTheme.shapes.large)
                .padding(horizontal = 14.dp, vertical = 11.dp),
                color = colors.onPrimaryContainer)
        }
    } else {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            Surface(Modifier.size(34.dp), shape = CircleShape, color = colors.primaryContainer) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(painterResource(R.drawable.login_airplane), contentDescription = null,
                        modifier = Modifier.size(18.dp), tint = colors.primary)
                }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Trip Mate", style = MaterialTheme.typography.labelLarge)
                Text(message, Modifier.widthIn(max = 300.dp)
                    .background(colors.surfaceContainerLow, MaterialTheme.shapes.large)
                    .padding(horizontal = 13.dp, vertical = 10.dp))
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PlanningSuggestions(options: List<String>, model: TripModel) {
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { option ->
            OutlinedButton({ model.sendPlanningMessage(option) }, enabled = !model.busy && !model.offline) { Text(option) }
        }
    }
}

private val paceLabels = linkedMapOf("relaxed" to "여유롭게", "balanced" to "보통 속도로", "packed" to "알차게")
private val visitStyleLabels = linkedMapOf("mixed" to "맛집·카페·관광", "sights" to "관광만", "free_sights" to "무료 산책·관광만")

private val movementLabels = linkedMapOf("transit" to "대중교통·도보", "walk" to "도보만", "car" to "자가용")

private fun preferenceSummary(preferences: JSONObject): String = buildList {
    preferences.optJSONArray("interests")?.let { categories ->
        for (index in 0 until categories.length()) {
            labels[categories.optString(index)]?.let { add("$it 위주") }
        }
    }
    paceLabels[preferences.text("pace")]?.let(::add)
    movementLabels[preferences.text("movement")]?.let(::add)
    if (preferences.has("walk_limit")) add("도보 최대 ${preferences.optInt("walk_limit")}분")
}.joinToString(" · ")

@Composable
private fun PlanningProposal(
    conditions: JSONObject, confirmed: JSONObject, enabled: Boolean, edit: () -> Unit, create: () -> Unit,
) {
    val dates = listOf(confirmed.text("start_date"), confirmed.text("end_date"))
        .filter(String::isNotBlank).distinct().joinToString(" ~ ")
    val budgetPeriod = if (conditions.text("budget_period") == "day") "하루" else "여행 전체"
    val budgetScope = if (conditions.text("budget_scope") == "person") "1인" else "일행 전체"
    val travelDetails = listOfNotNull(
        dates.takeIf(String::isNotBlank),
        conditions.optInt("people").takeIf { confirmed.has("people") }?.let { "${it}명" },
        confirmed.text("arrival_time").take(5).takeIf(String::isNotBlank)?.let { "$it 시작" },
        confirmed.text("departure_time").take(5).takeIf(String::isNotBlank)?.let { "$it 마무리" },
    )
    val movement = movementLabels[conditions.text("movement")] ?: "대중교통·도보"
    val car = conditions.text("movement") == "car"
    val startingPoint = conditions.text("trip_departure")
    val fuelEntered = conditions.optBoolean("intercity_fuel_entered")
    val intercityLabel = if (car && !fuelEntered) "왕복 기타 비용" else "왕복 교통비"
    val costs = "숙박 전체 ${won(conditions.optInt("lodging_total"))} · $intercityLabel ${won(conditions.optInt("intercity_total"))}"
    val interests = conditions.getJSONArray("interests").let { categories ->
        (0 until categories.length()).mapNotNull { labels[categories.getString(it)] }.joinToString(" · ")
    }
    Panel {
        Text(conditions.text("destination") + " 여행 초안", style = MaterialTheme.typography.titleMedium)
        if (travelDetails.isNotEmpty()) Text(travelDetails.joinToString(" · "))
        val style = conditions.text("visit_style")
        val courseFocus = if (style == "sights" || style == "free_sights") visitStyleLabels.getValue(style) else interests
        if (car && startingPoint.isNotBlank()) Text("여행 출발지 $startingPoint")
        Text("여행지 내 시작 지점 ${conditions.text("accommodation")} · $courseFocus")
        Text("$budgetScope $budgetPeriod 예산 ${won(conditions.optInt("budget"))}")
        Text(costs, style = MaterialTheme.typography.bodySmall)
        if (car) {
            Text(if (fuelEntered) "입력한 왕복 교통비와 여행지 내 예상 기름값 포함"
                else "출발지부터 여행지까지의 왕복 기름값을 추정해 예산에 포함해요.",
                style = MaterialTheme.typography.bodySmall)
        }
        Text("$movement · 하루 도보 최대 ${conditions.optInt("walk_limit")}분", style = MaterialTheme.typography.bodySmall)
        paceLabels[conditions.text("pace")]?.let {
            Text("일정 속도 $it", style = MaterialTheme.typography.bodySmall)
        }
        Text("말씀하지 않은 조건은 추천값으로 채웠어요.", style = MaterialTheme.typography.bodySmall)
        Button(create, Modifier.fillMaxWidth(), enabled = enabled) { Text("추천 코스 보기") }
        TextButton(edit, enabled = enabled) { Text("세부 설정 보기") }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Pick(options: Map<String, String>, selected: (String) -> Boolean, choose: (String) -> Unit) {
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (value, label) ->
            FilterChip(selected(value), { choose(value) }, { Text(label) }, modifier = Modifier.heightIn(min = 48.dp))
        }
    }
}

@Composable
private fun Toggle(label: String, selected: Boolean, change: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp)
        .toggleable(value = selected, role = Role.Checkbox, onValueChange = change),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Checkbox(selected, onCheckedChange = null)
        Text(label)
    }
}

@Composable
private fun DateChoice(label: String, value: String, enabled: Boolean, update: (String) -> Unit) {
    val context = LocalContext.current
    val initial = runCatching { LocalDate.parse(value) }.getOrElse { today() }
    ChoiceButton(label, value, enabled) {
        DatePickerDialog(context, { _, year, month, day ->
            update(LocalDate.of(year, month + 1, day).toString())
        }, initial.year, initial.monthValue - 1, initial.dayOfMonth).show()
    }
}

@Composable
private fun TimeChoice(label: String, value: String, enabled: Boolean, update: (String) -> Unit) {
    val context = LocalContext.current
    val initial = runCatching { LocalTime.parse(value) }.getOrDefault(LocalTime.of(9, 0))
    ChoiceButton(label, value.take(5), enabled) {
        TimePickerDialog(context, { _, hour, minute ->
            update(clock(hour * 60 + minute))
        }, initial.hour, initial.minute, android.text.format.DateFormat.is24HourFormat(context)).show()
    }
}

@Composable
private fun ChoiceButton(label: String, value: String, enabled: Boolean, onClick: () -> Unit) {
    OutlinedButton(onClick, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = enabled,
        shape = MaterialTheme.shapes.medium) {
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(label, style = MaterialTheme.typography.labelLarge)
            Text(value.ifBlank { "선택" }, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun ConditionForm(fields: JSONObject, enabled: Boolean, submit: (JSONObject) -> Unit) {
    var destination by rememberSaveable { mutableStateOf(fields.text("destination")) }
    var start by rememberSaveable { mutableStateOf(fields.text("start_date")) }
    var end by rememberSaveable { mutableStateOf(fields.text("end_date")) }
    var arrival by rememberSaveable { mutableStateOf(fields.text("arrival_time")) }
    var departure by rememberSaveable { mutableStateOf(fields.text("departure_time")) }
    var hotel by rememberSaveable { mutableStateOf(fields.text("accommodation")) }
    var people by rememberSaveable { mutableStateOf(fields.text("people")) }
    var budget by rememberSaveable { mutableStateOf(fields.text("budget")) }
    var period by rememberSaveable { mutableStateOf(fields.text("budget_period")) }
    var scope by rememberSaveable { mutableStateOf(fields.text("budget_scope")) }
    var move by rememberSaveable { mutableStateOf(fields.text("movement")) }
    var limit by rememberSaveable { mutableStateOf(fields.text("walk_limit")) }
    var pace by rememberSaveable { mutableStateOf(fields.text("pace")) }
    var visitStyle by rememberSaveable { mutableStateOf(fields.text("visit_style").ifBlank { "mixed" }) }
    var interests by rememberSaveable {
        val array = fields.optJSONArray("interests")
        mutableStateOf(if (array == null) "" else (0 until array.length()).joinToString(",") { array.optString(it) })
    }
    var tripDeparture by rememberSaveable { mutableStateOf(fields.text("trip_departure")) }
    var fuelEntered by rememberSaveable { mutableStateOf(fields.optBoolean("intercity_fuel_entered")) }
    var lodgingCost by rememberSaveable { mutableStateOf(fields.text("lodging_total")) }
    var intercityCost by rememberSaveable { mutableStateOf(fields.text("intercity_total")) }
    var error by rememberSaveable { mutableStateOf("") }

    Panel {
        SectionTitle("목적지와 날짜")
        Field("목적지 (예: 서울, 제주, 강릉)", destination, { destination = it })
        DateChoice("시작일", start, enabled) { start = it }
        DateChoice("종료일", end, enabled) { end = it }
        TimeChoice("여행지 도착", arrival, enabled) { arrival = it }
        TimeChoice("여행지 출발", departure, enabled) { departure = it }
        if (move == "car") {
            Field("여행 출발지 (예: 서울역)", tripDeparture, { tripDeparture = it })
        }
        Field("여행지 안의 숙소 또는 일정 시작 지점 (예: 해운대)", hotel, { hotel = it })
        Field("본인을 포함한 인원", people, { people = it }, KeyboardType.Number)
    }
    Panel {
        SectionTitle("예산")
        Field("예산 (원)", budget, { budget = it }, KeyboardType.Number)
        Text("예산 기간")
        Pick(linkedMapOf("day" to "하루", "trip" to "여행 전체"), { it == period }, { period = it })
        Text("예산 인원")
        Pick(linkedMapOf("person" to "1인", "group" to "일행 전체"), { it == scope }, { scope = it })
        Field("숙박비 전체 (원)", lodgingCost, { lodgingCost = it }, KeyboardType.Number)
        Field(if (move == "car" && !fuelEntered) "왕복 기타 비용 · 기름값 제외 (원)"
            else "왕복 교통비 · 일행 전체 (원)", intercityCost, { intercityCost = it }, KeyboardType.Number)
        if (move == "car") {
            Toggle("입력한 왕복 교통비에 기름값 포함", fuelEntered) { fuelEntered = it }
        }
    }
    Panel {
        SectionTitle("여행 취향")
        Text("코스 구성")
        Pick(visitStyleLabels, { it == visitStyle }) { visitStyle = it }
        if (visitStyle == "mixed") {
            Text("관심사")
            Pick(labels, { it in interests.split(",") }) { category ->
                val selected = interests.split(",").filter(String::isNotBlank)
                interests = (if (category in selected) selected - category else selected + category).joinToString(",")
            }
        }
        if (fields.has("pace")) {
            Text("일정 속도")
            Pick(paceLabels, { it == pace }, { pace = it })
        }
        Text("이동 방식")
        Pick(movementLabels, { it == move }, { move = it })
        Field("하루 최대 도보 (분)", limit, { limit = it }, KeyboardType.Number)
    }
    if (error.isNotBlank()) Banner(error, error = true)
    Button({
        val validDates = runCatching {
            LocalDate.parse(start.trim())
            LocalDate.parse(end.trim())
            LocalTime.parse(arrival.trim())
            LocalTime.parse(departure.trim())
        }.isSuccess
        val selected = if (visitStyle == "mixed") interests.split(",").filter { it in labels } else listOf("sight")
        if (!validDates || hotel.isBlank() || selected.isEmpty() ||
            listOf(period, scope, move).any(String::isBlank) ||
            people.toIntOrNull() == null || budget.toIntOrNull() == null || limit.toIntOrNull() == null ||
            lodgingCost.toIntOrNull() == null || intercityCost.toIntOrNull() == null ||
            move == "car" && tripDeparture.trim().length !in 1..150) {
            error = "날짜·시각 형식과 필수 여행 조건을 확인해 주세요."
        } else {
            error = ""
            submit(json("destination" to destination, "start_date" to start.trim(), "end_date" to end.trim(),
                "arrival_time" to arrival.trim(), "departure_time" to departure.trim(), "accommodation" to hotel,
                "people" to people.toInt(), "budget" to budget.toInt(), "budget_period" to period, "budget_scope" to scope,
                "interests" to JSONArray(selected), "visit_style" to visitStyle, "movement" to move, "walk_limit" to limit.toInt(),
                "include_lodging" to true, "include_intercity" to true,
                "lodging_total" to (lodgingCost.toIntOrNull() ?: 0),
                "intercity_total" to (intercityCost.toIntOrNull() ?: 0)).apply {
                if (pace.isNotBlank()) put("pace", pace)
                if (move == "car") {
                    put("trip_departure", tripDeparture.trim())
                    put("intercity_fuel_entered", fuelEntered)
                }
                put("luggage_storage", move != "car" && fields.optBoolean("luggage_storage"))
                if (fields.has("suggest_lodging")) {
                    put("suggest_lodging", fields.optBoolean("suggest_lodging") && hotel == fields.text("accommodation"))
                }
            })
        }
    }, Modifier.fillMaxWidth().heightIn(min = 52.dp), enabled = enabled) { Text("이 설정으로 일정 짜기") }
}

@Composable
private fun TripScreen(
    model: TripModel, saved: SavedTrip, requestedPlace: String, clearRequest: () -> Unit,
    requestedMemory: String, openCourseChat: (String) -> Unit,
) {
    val version = saved.version
    val plan = version?.optJSONObject("plan")
    if (version == null || plan == null) {
        Title(saved.trip.optJSONObject("conditions")?.text("destination").orEmpty().ifBlank { "여행 일정" })
        Panel {
            SectionTitle(when {
                !model.busy -> "확정된 일정이 없어요"
                model.progress.isBlank() -> "여행을 불러오고 있어요"
                else -> "일정을 만들고 있어요"
            })
            if (model.busy) Text(model.progress.ifBlank { "여행 조건을 불러오는 중" },
                Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            else TextButton(model::retry, enabled = !model.offline) { Text("일정 다시 생성") }
        }
        return
    }
    val days = plan.objects("days")
    val id = saved.trip.text("id")
    var index by rememberSaveable(id) { mutableStateOf(0) }
    var tab by rememberSaveable(id) { mutableStateOf(if (requestedMemory.isNotBlank()) "memories" else "plan") }
    LaunchedEffect(requestedMemory) {
        if (requestedMemory.isNotBlank()) tab = "memories"
    }
    var selectedId by rememberSaveable(id) { mutableStateOf("") }
    var restore by rememberSaveable(id) { mutableStateOf(0) }
    LaunchedEffect(requestedPlace, days) {
        if (requestedPlace.isNotBlank()) {
            val dayIndex = days.indexOfFirst { entry -> entry.objects("items").any { it.text("id") == requestedPlace } }
            if (dayIndex >= 0) {
                index = dayIndex
                tab = "plan"
                selectedId = requestedPlace
            }
            clearRequest()
        }
    }
    val day = days.getOrNull(index) ?: days.firstOrNull() ?: return
    val date = day.text("date")
    val conditions = saved.trip.getJSONObject("conditions")
    val items = withRouteOrigins(day.objects("items"), conditions.text("accommodation"))
    LaunchedEffect(tab, id, date) { if (tab == "weather") model.weather(id, date) }
    val editable = !model.busy && !model.offline
    Title(saved.trip.getJSONObject("conditions").text("destination") + " 여행", "버전 " + version.optInt("number") + " · 일행 예상 합계 " + won(plan.optInt("total")))
    val generationSource = when (plan.text("generation_source")) {
        "gemini" -> "최초 일정 · Gemini 초안, 서버 검증"
        "rules" -> "최초 일정 · 서버 규칙으로 생성"
        else -> ""
    }
    if (generationSource.isNotBlank()) Text(generationSource, style = MaterialTheme.typography.labelMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant)
    Pick(linkedMapOf("plan" to "내 코스", "map" to "지도", "weather" to "날씨",
        "history" to "변경 기록", "memories" to "추억"),
        { it == tab }) { next ->
        tab = next
        if (next == "history" && editable) model.versions()
    }
    if (tab == "plan") CourseShareControls(model, id, version.optInt("number"), editable)
    if (tab in listOf("plan", "map", "weather")) {
        Pick(days.mapIndexed { number, entry ->
            val dateLabel = entry.text("date").substringAfter('-').replace('-', '.')
            number.toString() to "${number + 1}일차 · $dateLabel"
        }.toMap(),
            { it == index.toString() }) { selected ->
            index = selected.toInt()
        }
    }
    when (tab) {
        "plan" -> {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween) {
                SectionTitle("방문 순서")
                TextButton({ openCourseChat(date) }, enabled = editable) { Text("채팅에서 일정 바꾸기") }
            }
            plan.optJSONObject("luggage_storage")?.let { LuggageSuggestion(it) }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items.forEachIndexed { order, item ->
                    val place = item.getJSONObject("place")
                    val status = listOfNotNull(
                        labels[place.text("category")],
                        "방문 완료".takeIf { item.optBoolean("completed") },
                        "일정 고정".takeIf { item.optBoolean("locked") },
                    ).joinToString(" · ")
                    val summary = listOf(status, itemSummary(item)).filter(String::isNotBlank).joinToString("\n")
                    VisitRow(order + 1, place.text("name"), summary) { selectedId = item.text("id") }
                }
            }
            Panel {
                SectionTitle("하루 요약")
                Text("예상 비용 ${won(day.optInt("total"))} · 예상 도보 ${day.optInt("walk")}분",
                    style = MaterialTheme.typography.titleMedium)
                if (!day.isNull("distance_m")) {
                    val source = if (day.optBoolean("distance_estimated")) "추정 포함" else "경로 API"
                    Text("총 이동 ${distanceText(day.optInt("distance_m"))} · ${day.optInt("travel_minutes")}분 ($source)")
                    if (day.optInt("route_orders_compared") > 1) {
                        Text("이동거리가 짧은 방문 순서를 골랐어요.", style = MaterialTheme.typography.bodySmall)
                    }
                }
                if (day.has("transport_cost")) {
                    val transport = day.optInt("transport_cost")
                    val fuel = day.optInt("fuel_cost")
                    if (transport > 0) {
                        Text("여행지 이동비 ${won(transport)}" +
                            if (fuel > 0) " · 예상 기름값 ${won(fuel)} 포함" else "")
                    }
                }
                if (day.optInt("fixed_cost") > 0) Text("숙박비·왕복 교통비 하루 배분액 " + won(day.optInt("fixed_cost")))
                if (plan.has("intercity_fuel_cost") && plan.optInt("intercity_drive_km") > 0) {
                    Text("${plan.text("trip_departure")} 출발 · 왕복 약 ${plan.optInt("intercity_drive_km")}km · 기름값 추정 ${won(plan.optInt("intercity_fuel_cost"))}",
                        style = MaterialTheme.typography.bodySmall)
                }
            }
            plan.optJSONArray("warnings")?.let { warnings ->
                for (i in 0 until warnings.length()) {
                    val warning = warnings.getString(i)
                    if (!warning.contains("최근 블로그 언급") && !warning.startsWith("운영시간이 미확인")) {
                        Banner(warning)
                    }
                }
            }
            plan.optJSONObject("lodging")?.let { place -> LodgingSuggestion(place) }
        }
        "map" -> RouteMap(model, id, version.optInt("number"), date, items) { selectedId = it.text("id") }
        "weather" -> WeatherPanel(date, model.forecast, model.weatherLoading) { model.weather(id, date) }
        "memories" -> MemoryAlbum(model, tripId = id, initialMemoryId = requestedMemory)
        "history" -> {
            TextButton(model::versions, enabled = editable) { Text("기록 새로고침") }
            if (model.history.isEmpty() && !model.busy) {
                Text(if (model.offline) "온라인에서 변경 기록을 불러올 수 있어요." else "표시할 변경 기록이 없어요.")
            }
            model.history.forEach { entry ->
                val number = entry.optInt("number")
                Surface(onClick = { model.preview(number) }, enabled = editable,
                    shape = MaterialTheme.shapes.medium) {
                    ListItem(
                        headlineContent = { Text(if (number == version.optInt("number")) "버전 $number · 현재 일정" else "버전 $number") },
                        supportingContent = { Text(entry.text("reason")) },
                        trailingContent = { Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null) },
                    )
                }
            }
            model.preview?.let { previous ->
                val number = previous.optInt("number")
                val old = previous.getJSONObject("plan")
                Panel {
                    Text("버전 $number", style = MaterialTheme.typography.titleLarge)
                    old.objects("days").forEach { PlanDay(it.text("date"), old, it.text("date")) }
                    if (number != version.optInt("number")) {
                        OutlinedButton({ restore = number }, enabled = editable) { Text("이 버전 복원") }
                    }
                }
            }
        }
    }
    items.find { it.text("id") == selectedId }?.let { item ->
        PlaceDialog(item, model, dismiss = { selectedId = "" })
    }
    if (restore > 0) AlertDialog(onDismissRequest = { restore = 0 },
        title = { Text("버전 $restore 복원") },
        text = { Text("선택한 일정 내용으로 새 버전을 저장합니다.") },
        confirmButton = { TextButton({ model.restore(restore); restore = 0 }) { Text("복원") } },
        dismissButton = { TextButton({ restore = 0 }) { Text("취소") } })
}

@Composable
private fun VisitRow(number: Int, title: String, detail: String, enabled: Boolean = true, onClick: () -> Unit) {
    Surface(onClick = onClick, modifier = Modifier.fillMaxWidth(), enabled = enabled,
        shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surface) {
        ListItem(
            leadingContent = {
                Surface(shape = androidx.compose.foundation.shape.CircleShape,
                    color = MaterialTheme.colorScheme.primaryContainer) {
                    Text(number.toString(), Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                        style = MaterialTheme.typography.labelLarge)
                }
            },
            headlineContent = { Text(title, style = MaterialTheme.typography.titleMedium) },
            supportingContent = {
                Text(detail, Modifier.padding(top = 4.dp), style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            },
            trailingContent = { Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null) },
            colors = ListItemDefaults.colors(containerColor = Color.Transparent),
        )
    }
}

@Composable
private fun LocationPicker(enabled: Boolean, selected: Boolean, onSelect: (DeparturePoint) -> Unit) {
    val context = LocalContext.current
    var status by remember { mutableStateOf("") }
    var signal by remember { mutableStateOf<CancellationSignal?>(null) }
    DisposableEffect(Unit) { onDispose { signal?.cancel() } }

    fun receive(location: Location?) {
        signal = null
        status = when {
            location == null -> "위치를 확인할 수 없습니다. 출발 지점을 직접 입력해 주세요."
            location.latitude !in 33.0..39.0 || location.longitude !in 124.0..132.0 ->
                "국내 지역에서만 현재 위치를 사용할 수 있습니다."
            else -> {
                onSelect(DeparturePoint(location.latitude, location.longitude))
                ""
            }
        }
    }

    fun locate() {
        val manager = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
        try {
            if (Build.VERSION.SDK_INT >= 30 && manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                val request = CancellationSignal()
                signal = request
                status = "현재 위치 확인 중"
                manager.getCurrentLocation(LocationManager.NETWORK_PROVIDER, request, context.mainExecutor, ::receive)
            } else {
                val recent = manager.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)
                    ?.takeIf { SystemClock.elapsedRealtimeNanos() - it.elapsedRealtimeNanos < 120_000_000_000L }
                receive(recent)
            }
        } catch (_: SecurityException) {
            receive(null)
        } catch (_: IllegalArgumentException) {
            receive(null)
        }
    }

    val permission = Manifest.permission.ACCESS_COARSE_LOCATION
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) locate() else status = "위치 권한이 없으면 출발 지점을 직접 입력할 수 있습니다."
    }
    TextButton({
        if (context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED) locate()
        else launcher.launch(permission)
    }, enabled = enabled && signal == null) {
        Text(if (selected) "현재 위치 사용 중 · 다시 조회" else "현재 위치 사용")
    }
    if (status.isNotBlank()) Text(status)
}

private fun withRouteOrigins(items: List<JSONObject>, firstOrigin: String): List<JSONObject> =
    items.mapIndexed { index, item ->
        val route = item.getJSONObject("route")
        if (route.text("from_name").isNotBlank()) return@mapIndexed item
        val previous = items.getOrNull(index - 1)?.getJSONObject("place")
        val origin = previous?.text("name") ?: firstOrigin.ifBlank { "여행 시작 지점" }
        val incoming = JSONObject(route.toString()).put("from_name", origin)
        previous?.let {
            val latitude = it.optDouble("lat")
            val longitude = it.optDouble("lon")
            if (latitude.isFinite() && longitude.isFinite()) incoming.put("from_lat", latitude).put("from_lon", longitude)
        }
        JSONObject(item.toString()).put("route", incoming)
    }

@Composable
private fun WeatherPanel(date: String, forecast: JSONObject?, loading: Boolean, refresh: () -> Unit) {
    val weather = forecast?.takeIf { it.text("date") == date }
    Panel {
        SectionTitle("여행지 날씨")
        Text(date, color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (loading) {
            Text("예보를 불러오고 있어요.", Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        } else if (weather == null || weather.text("status") == "unavailable") {
            Text("이 날짜의 예보를 확인할 수 없어요. 출발일이 가까워지면 다시 조회해 주세요.")
        } else {
            val condition = when (weather.optInt("weather_code", -1)) {
                0 -> "☀️ 맑음"
                1, 2 -> "🌤️ 구름 조금"
                3 -> "☁️ 흐림"
                45, 48 -> "🌫️ 안개"
                51, 53, 55, 56, 57 -> "🌦️ 이슬비"
                61, 63, 65, 66, 67 -> "🌧️ 비"
                71, 73, 75, 77, 85, 86 -> "❄️ 눈"
                80, 81, 82 -> "🌦️ 소나기"
                95, 96, 99 -> "⛈️ 뇌우"
                else -> "날씨 상태 미확인"
            }
            Text(condition, style = MaterialTheme.typography.titleLarge)
            val low = weather.optDouble("temperature_2m_min").takeIf(Double::isFinite)
            val high = weather.optDouble("temperature_2m_max").takeIf(Double::isFinite)
            val temperatures = listOfNotNull(low?.let { "최저 ${Math.round(it)}°C" },
                high?.let { "최고 ${Math.round(it)}°C" })
            Text(temperatures.joinToString(" · ").ifBlank { "기온 미확인" })
            val chance = weather.optInt("precipitation_probability_max", -1)
            val precipitation = when {
                chance > 0 -> "강수 가능 · 최대 ${chance}%"
                chance == 0 -> "강수 확률 0%"
                weather.optBoolean("rain") -> "강수 가능"
                weather.isNull("rain") -> "강수 정보 미확인"
                else -> "강수 예보 없음"
            }
            Text(precipitation)
            if (weather.text("status") == "stale") Text("마지막으로 받은 예보예요.")
            weather.text("source").takeIf(String::isNotBlank)?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
        }
        TextButton(refresh, enabled = !loading) { Text("날씨 새로고침") }
    }
}

@Composable
private fun LuggageSuggestion(storage: JSONObject) {
    val context = LocalContext.current
    Panel {
        SectionTitle("짐 보관")
        if (storage.text("name").isNotBlank()) {
            Text(storage.text("name"), style = MaterialTheme.typography.titleMedium)
            Text(storage.text("address"))
            Text("방문 전에 이용 시간과 캐리어 보관 가능 여부를 확인해 주세요.",
                style = MaterialTheme.typography.bodySmall)
        } else {
            Text("첫 일정 전에 출발역 물품보관함이나 숙소의 체크인 전 짐 보관을 확인해 보세요.")
        }
        val link = storage.text("url").takeIf { it.startsWith("https://place.map.kakao.com/") }
            ?: storage.text("area").takeIf(String::isNotBlank)?.let {
                Uri.Builder().scheme("https").authority("map.kakao.com").appendPath("link")
                    .appendPath("search").appendPath("$it 물품보관함").build().toString()
            }
        if (link != null) {
            TextButton({ runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link))) } }) {
                Text("카카오맵에서 짐 보관 확인")
            }
        }
    }
}

private fun admissionLabel(place: JSONObject): String? = when (place.text("admission")) {
    "verified_free" -> "무료 입장 · 공식 안내"
    "public_walk" -> "입장료 예상 0원 · 현장 확인 필요"
    "demo_free" -> "시연용 무료 산책"
    else -> null
}

private fun itemSummary(item: JSONObject): String {
    val route = item.getJSONObject("route")
    val mode = when (route.text("mode")) {
        "walk" -> "도보"
        "car" -> "자가용"
        else -> "대중교통"
    }
    val origin = route.text("from_name").takeIf(String::isNotBlank)?.let { "$it 출발 · " }.orEmpty()
    val bus = if (route.optInt("bus_minutes") > 0) "\n버스 포함 대중교통 ${route.optInt("bus_minutes")}분" else ""
    val start = item.optInt("start")
    val end = item.optInt("end")
    val distance = if (route.isNull("distance_m")) "" else " · " + distanceText(route.optInt("distance_m"))
    return clock(start) + "–" + clock(end) + " · 체류 " + (end - start) + "분\n" +
        origin + mode + " 이동 " + route.optInt("minutes") + "분" + distance +
        " · 예상 " + won(item.optInt("cost")) + bus +
        admissionLabel(item.getJSONObject("place"))?.let { "\n$it" }.orEmpty()
}

@Composable
private fun LodgingSuggestion(place: JSONObject) {
    val context = LocalContext.current
    Panel {
        Text("숙소 후보", style = MaterialTheme.typography.titleMedium)
        Text(place.text("name"))
        Text(listOf(place.text("locality"), place.text("source")).filter(String::isNotBlank).joinToString(" · "))
        Text("객실과 요금은 예약 전에 확인해 주세요.", style = MaterialTheme.typography.bodySmall)
        if (place.text("url").startsWith("https://place.map.kakao.com/")) {
            TextButton({
                runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(place.text("url")))) }
            }) { Text("카카오맵에서 숙소 보기") }
        }
    }
}

@Composable
private fun PlanDay(label: String, plan: JSONObject, date: String) {
    val day = plan.objects("days").firstOrNull { it.text("date") == date } ?: return
    Text(label + " · " + won(day.optInt("total")), style = MaterialTheme.typography.titleMedium)
    day.objects("items").forEach { item ->
        Text(clock(item.optInt("start")) + "  " + item.getJSONObject("place").text("name"))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PlaceDialog(item: JSONObject, model: TripModel, dismiss: () -> Unit) {
    val itemId = item.text("id")
    val place = item.getJSONObject("place")
    var completed by rememberSaveable(itemId) { mutableStateOf(item.optBoolean("completed")) }
    var locked by rememberSaveable(itemId) { mutableStateOf(item.optBoolean("locked")) }
    var choosing by rememberSaveable(itemId) { mutableStateOf(false) }
    var skipped by rememberSaveable(itemId) { mutableStateOf(arrayListOf<String>()) }
    val editable = !model.busy && !model.offline
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    fun close() {
        model.dismissReplacement()
        dismiss()
    }
    fun suggest(exclude: String = "") {
        if (exclude.isNotBlank()) skipped = ArrayList((skipped + exclude).distinct().takeLast(40))
        model.suggestReplacement(itemId, skipped)
    }

    ModalBottomSheet(onDismissRequest = { if (!model.busy) close() }, sheetState = sheet,
        containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, bottom = 20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(if (choosing) "다른 장소 추천" else place.text("name"),
                    Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
                IconButton({ close() }, enabled = !model.busy) {
                    Icon(Icons.Filled.Close, contentDescription = "장소 상세 닫기")
                }
            }
            if (choosing) {
                Text("지금 코스 · " + place.text("name"), color = MaterialTheme.colorScheme.onSurfaceVariant)
                val candidate = model.replacement?.optJSONObject("candidate")
                if (candidate != null) {
                    val candidatePlace = candidate.getJSONObject("place")
                    Text(candidatePlace.text("name"), style = MaterialTheme.typography.titleLarge)
                    PlaceFacts(candidate)
                    model.replacement?.optInt("day_total")?.let { Text("교체 후 하루 예상 비용 · " + won(it)) }
                    Button({ model.confirmReplacement { close() } }, Modifier.fillMaxWidth().heightIn(min = 52.dp),
                        enabled = editable) { Text("이 장소로 바꾸기") }
                    OutlinedButton({ suggest(candidatePlace.text("id")) }, Modifier.fillMaxWidth(),
                        enabled = editable) { Text("관심 없음") }
                } else if (model.busy) {
                    Text("시간과 이동이 맞는 장소를 찾고 있어요.", Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                } else if (editable) {
                    OutlinedButton({ suggest() }) { Text("다시 찾아보기") }
                }
                if (model.error.isNotBlank()) Banner(model.error, error = true)
                TextButton({ close() }, enabled = !model.busy) { Text("기존 장소 유지") }
            } else {
                PlaceFacts(item)
                if (!model.offline) {
                    if (!item.optBoolean("completed") && !item.optBoolean("locked")) {
                        OutlinedButton({
                            choosing = true
                            suggest(place.text("id"))
                        }, Modifier.fillMaxWidth(), enabled = editable) { Text("관심 없음") }
                    }
                    HorizontalDivider()
                    Toggle("방문 완료", completed) { if (!model.busy) completed = it }
                    Toggle("예약·일정 고정", locked) { if (!model.busy) locked = it }
                    Button({
                        model.mark(item, completed, locked)
                        close()
                    }, Modifier.fillMaxWidth().heightIn(min = 52.dp), enabled = editable) { Text("상태 저장") }
                }
            }
        }
    }
}

@Composable
private fun PlaceFacts(item: JSONObject) {
    val context = LocalContext.current
    val place = item.getJSONObject("place")
    Text(itemSummary(item), style = MaterialTheme.typography.bodyLarge)
    place.text("address").takeIf(String::isNotBlank)?.let { Text(it) }
    val hoursSource = place.text("hours_source")
    val hoursUrl = place.text("hours_url")
    if (hoursSource.isNotBlank() && hoursUrl.startsWith("https://")) {
        TextButton({ runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(hoursUrl))) } }) {
            Text("운영시간 안내 · $hoursSource")
        }
        if (hoursSource.startsWith("© OpenStreetMap")) {
            TextButton({
                runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.openstreetmap.org/copyright"))) }
            }) { Text("OpenStreetMap 데이터 이용 안내") }
        }
    }
    val admissionUrl = place.text("admission_url")
    if (place.text("admission") == "verified_free" && admissionUrl.startsWith("https://")) {
        TextButton({ runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(admissionUrl))) } }) {
            Text("공식 이용요금 안내")
        }
    }
    Text("장소 출처 · " + place.text("source") + "\n경로 출처 · " + item.getJSONObject("route").text("source"),
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    place.text("fetched_at").takeIf(String::isNotBlank)?.let {
        Text("조회 시각 · $it", style = MaterialTheme.typography.bodySmall)
    }
    val kakao = place.text("url").takeIf { it.startsWith("https://place.map.kakao.com/") }
    val lat = place.optDouble("lat")
    val lon = place.optDouble("lon")
    val mapLink = kakao ?: if (lat.isFinite() && lon.isFinite()) {
        "https://www.openstreetmap.org/?mlat=$lat&mlon=$lon#map=17/$lat/$lon"
    } else null
    if (mapLink != null) {
        TextButton({ runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(mapLink))) } }) {
            Text(if (kakao != null) "카카오맵에서 장소·운영시간 보기" else "지도에서 위치 보기")
        }
    }
    val route = item.getJSONObject("route")
    val fromLat = route.optDouble("from_lat")
    val fromLon = route.optDouble("from_lon")
    if (route.optInt("minutes") > 0 && route.optInt("bus_minutes") == 0) {
        Text("버스 경로 미확인", color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (fromLat.isFinite() && fromLon.isFinite() && lat.isFinite() && lon.isFinite() &&
        (fromLat != lat || fromLon != lon)) {
        val directions = kakaoDirections("traffic", route.text("from_name"), DeparturePoint(fromLat, fromLon), place)
        TextButton({ runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, directions)) } }) {
            Text("카카오맵에서 버스·대중교통 보기")
        }
    }
}

private fun kakaoDirections(mode: String, origin: String, point: DeparturePoint, place: JSONObject): Uri =
    Uri.Builder().scheme("https").authority("map.kakao.com")
        .appendPath("link").appendPath("by").appendPath(mode)
        .appendPath("${origin.replace(',', ' ')},${point.lat},${point.lon}")
        .appendPath("${place.text("name").replace(',', ' ')},${place.optDouble("lat")},${place.optDouble("lon")}")
        .build()

private class RouteMapWebView(context: android.content.Context) : android.webkit.WebView(context) {
    override fun dispatchTouchEvent(event: android.view.MotionEvent): Boolean {
        if (event.actionMasked == android.view.MotionEvent.ACTION_DOWN) {
            parent?.requestDisallowInterceptTouchEvent(true)
        }
        val handled = super.dispatchTouchEvent(event)
        if (!handled || event.actionMasked == android.view.MotionEvent.ACTION_UP ||
            event.actionMasked == android.view.MotionEvent.ACTION_CANCEL
        ) {
            parent?.requestDisallowInterceptTouchEvent(false)
        }
        return handled
    }
}

@Composable
private fun RouteMap(
    model: TripModel, id: String, version: Int, date: String, items: List<JSONObject>, open: (JSONObject) -> Unit,
) {
    SectionTitle("내 코스 지도")
    if (items.isEmpty()) {
        Banner("이날 지도에 표시할 장소가 없어요.")
        return
    }
    val context = LocalContext.current
    val mapHeight = 360.dp
    var routes by remember(id, version, date) { mutableStateOf<JSONObject?>(null) }
    var loading by remember(id, version, date) { mutableStateOf(true) }
    var failed by remember(id, version, date) { mutableStateOf(false) }
    var retry by remember(id, version, date) { mutableStateOf(0) }
    LaunchedEffect(id, version, date, retry, items.size) {
        loading = true
        failed = false
        try {
            routes = model.mapRoutes(id, version, date)
        } catch (cancelled: kotlinx.coroutines.CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            failed = true
        } finally {
            loading = false
        }
    }
    val segments = routes?.objects("segments").orEmpty()
    val mapPaths = JSONArray()
    segments.forEach { segment ->
        val paths = segment.optJSONArray("paths") ?: return@forEach
        for (index in 0 until paths.length()) {
            paths.optJSONArray(index)?.let(mapPaths::put)
        }
    }
    val latestItems by rememberUpdatedState(items)
    val latestOpen by rememberUpdatedState(open)
    val points = JSONArray()
    items.forEachIndexed { index, item ->
        val place = item.getJSONObject("place")
        points.put(json("lat" to place.getDouble("lat"), "lon" to place.getDouble("lon"),
            "number" to (index + 1), "label" to ((index + 1).toString() + " · " + place.text("name"))))
    }
    val kakaoKey = routes?.optString("kakao_map_javascript_key").orEmpty()
    val mapOrigin = if (kakaoKey.isBlank()) "https://tripmate.invalid/" else BuildConfig.API_URL.trimEnd('/') + "/"
    val html = """
        <!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="stylesheet" href="https://tripmate.invalid/leaflet/leaflet.css">
        <style>
        html,body{margin:0;overflow:hidden}
        #map{height:${mapHeight.value.toInt()}px;touch-action:none}
        #tile-status{position:absolute;z-index:1000;left:48px;right:10px;top:10px;
          padding:8px;background:white;border-radius:8px;font:13px system-ui}
        #map-provider{position:absolute;bottom:4px;left:4px;z-index:1000;pointer-events:none;
          background:#fffe;padding:2px 6px;border-radius:4px;font:11px system-ui}
        .visit-marker{background:#0877ab;color:#fff;border:2px solid white;border-radius:50%;
          text-align:center;font:700 15px/28px system-ui;box-shadow:0 1px 4px #182c39}
        button.visit-marker{width:32px;height:32px;padding:0;cursor:pointer}
        </style></head><body><div id="map" aria-label="선택한 날짜의 방문 장소 지도"></div>
        <div id="tile-status" role="status" hidden>배경 지도를 불러오지 못했어요. 방문 번호는 누를 수 있어요.</div>
        <div id="map-provider" hidden></div>
        <script src="https://tripmate.invalid/leaflet/leaflet.js"></script>
        <script>
        const points = POINTS;
        const paths = ROUTE_PATHS;
        const kakaoKey = KAKAO_SDK_KEY;
        const tileStatus = document.getElementById('tile-status');
        const providerLabel = document.getElementById('map-provider');
        let mapElement = document.getElementById('map');
        let resizeMap = () => {};
        let showingOpenStreetMap = false;

        function openPlace(point) {
            window.location.href = 'https://tripmate.invalid/place/' + point.number;
        }
        function showProvider(name) {
            providerLabel.textContent = '지도 배경 · ' + name;
            providerLabel.hidden = false;
        }
        function resizeViewport() {
            // WebView can resolve percentage and viewport-based CSS heights to zero.
            if (window.innerHeight > 0) mapElement.style.height = window.innerHeight + 'px';
            resizeMap();
        }
        window.addEventListener('resize', resizeViewport);
        resizeViewport();

        function showOpenStreetMap() {
            if (showingOpenStreetMap) return;
            showingOpenStreetMap = true;
            const container = mapElement.cloneNode(false);
            mapElement.replaceWith(container);
            mapElement = container;
            const map = L.map(container);
            L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
                maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            }).on('tileerror', () => tileStatus.hidden = false)
              .on('tileload', () => tileStatus.hidden = true).addTo(map);
            const bounds = L.latLngBounds(points.map(p => [p.lat,p.lon]));
            paths.forEach(path => {
                const line = L.polyline(path, {color:'#0877ab',weight:4,dashArray:'6 7',interactive:false}).addTo(map);
                bounds.extend(line.getBounds());
            });
            points.forEach(p => {
                const marker = L.divIcon({className:'visit-marker',html:String(p.number),iconSize:[32,32]});
                L.marker([p.lat,p.lon],{icon:marker,title:p.label,alt:p.label}).addTo(map)
                    .on('click', () => openPlace(p));
            });
            map.fitBounds(bounds,{padding:[30,30],maxZoom:15,animate:false});
            resizeMap = () => map.invalidateSize({animate:false,pan:false});
            requestAnimationFrame(resizeViewport);
            showProvider('OpenStreetMap');
        }

        function showKakao(maps, tilesReady) {
            const coordinate = (lat, lon) => new maps.LatLng(lat, lon);
            const first = points[0];
            const center = coordinate(first.lat, first.lon);
            const map = new maps.Map(mapElement, {center,level:4,draggable:true,scrollwheel:true});
            const bounds = new maps.LatLngBounds();
            maps.event.addListener(map, 'tilesloaded', tilesReady);

            paths.forEach(path => {
                const coordinates = path.map(([lat, lon]) => coordinate(lat, lon));
                coordinates.forEach(position => bounds.extend(position));
                new maps.Polyline({
                    map,path:coordinates,strokeWeight:4,strokeColor:'#0877ab',
                    strokeOpacity:1,strokeStyle:'shortdash'
                });
            });
            points.forEach(p => {
                const position = coordinate(p.lat, p.lon);
                bounds.extend(position);
                const marker = document.createElement('button');
                marker.type = 'button';
                marker.className = 'visit-marker';
                marker.textContent = String(p.number);
                marker.setAttribute('aria-label', p.label);
                marker.addEventListener('click', () => openPlace(p));
                new maps.CustomOverlay({map,position,content:marker,yAnchor:0.5,clickable:true});
            });
            if (!bounds.getSouthWest().equals(bounds.getNorthEast())) {
                map.setBounds(bounds, 30, 30, 30, 30);
            }
            resizeMap = () => {
                const currentCenter = map.getCenter();
                map.relayout();
                map.setCenter(currentCenter);
            };
            requestAnimationFrame(resizeViewport);
        }

        if (kakaoKey) {
            const timeout = setTimeout(showOpenStreetMap, 7000);
            const fallback = () => {
                clearTimeout(timeout);
                showOpenStreetMap();
            };
            const sdk = document.createElement('script');
            sdk.src = 'https://dapi.kakao.com/v2/maps/sdk.js?autoload=false&appkey=' + encodeURIComponent(kakaoKey);
            sdk.onerror = fallback;
            sdk.onload = () => {
                if (!window.kakao?.maps?.load) return fallback();
                window.kakao.maps.load(() => {
                    if (showingOpenStreetMap) return;
                    try {
                        showKakao(window.kakao.maps, () => {
                            if (showingOpenStreetMap) return;
                            clearTimeout(timeout);
                            showProvider('카카오맵');
                        });
                    } catch (error) {
                        fallback();
                    }
                });
            };
            document.head.appendChild(sdk);
        } else {
            showOpenStreetMap();
        }
        </script></body></html>
    """.trimIndent().replace("ROUTE_PATHS", mapPaths.toString())
        .replace("KAKAO_SDK_KEY", JSONObject.quote(kakaoKey).replace("<", "\\u003c"))
        .replace("POINTS", points.toString().replace("<", "\\u003c"))
    Text(if (mapPaths.length() > 0) "점선은 방문지 사이의 이동 경로예요. 번호를 누르면 장소 상세가 열려요."
        else "번호를 누르면 장소 상세가 열려요.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    androidx.compose.ui.viewinterop.AndroidView(
        factory = { context ->
            RouteMapWebView(context).apply {
                webViewClient = object : android.webkit.WebViewClient() {
                    override fun shouldInterceptRequest(
                        view: android.webkit.WebView, request: android.webkit.WebResourceRequest,
                    ): android.webkit.WebResourceResponse? {
                        val url = request.url
                        val path = url.path
                        if (url.scheme == "https" && url.host == "tripmate.invalid" &&
                            (path == "/leaflet/leaflet.js" || path == "/leaflet/leaflet.css")) {
                            val mime = if (path.endsWith(".js")) "text/javascript" else "text/css"
                            return android.webkit.WebResourceResponse(mime, "UTF-8", context.assets.open(path.removePrefix("/")))
                        }
                        return super.shouldInterceptRequest(view, request)
                    }

                    override fun shouldOverrideUrlLoading(
                        view: android.webkit.WebView, request: android.webkit.WebResourceRequest,
                    ): Boolean {
                        if (!request.isForMainFrame) return true
                        val target = request.url
                        if (target.scheme == "https" && target.host == "tripmate.invalid" &&
                            target.pathSegments.size == 2 && target.pathSegments[0] == "place") {
                            val number = target.pathSegments[1].toIntOrNull()
                            if (number != null && number in 1..latestItems.size) {
                                latestOpen(latestItems[number - 1])
                            }
                        } else if (target.scheme == "https" && target.host == "www.openstreetmap.org" &&
                            target.path in setOf("/copyright", "/fixthemap")) {
                            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, target)) }
                        }
                        return true
                    }
                }
                settings.userAgentString = settings.userAgentString + " TripMate/" + BuildConfig.VERSION_NAME
                settings.javaScriptEnabled = true
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.mixedContentMode = android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW
            }
        },
        update = { view -> if (view.tag != html) {
            view.tag = html
            view.loadDataWithBaseURL(mapOrigin, html, "text/html", "UTF-8", null)
        }},
        modifier = Modifier.fillMaxWidth().height(mapHeight).clip(MaterialTheme.shapes.large),
        onRelease = { it.destroy() }
    )
    val routeSources = segments.map { it.text("source") }.filter(String::isNotBlank).distinct()
    if (routeSources.isNotEmpty()) {
        Text("길찾기 · " + routeSources.joinToString(" / "),
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (routeSources.any { it.startsWith("OSRM") }) {
        TextButton({
            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.openstreetmap.org/fixthemap"))) }
        }) { Text("지도 오류 제보") }
    }
    when {
        loading -> Text("방문지 사이 경로를 불러오고 있어요.", style = MaterialTheme.typography.bodySmall)
        failed -> TextButton({ retry++ }) { Text("지도 경로 다시 불러오기") }
    }
    segments.filter { it.text("status") in setOf("partial", "unavailable") }.forEach { segment ->
        val from = segment.optInt("from")
        val to = segment.optInt("to")
        val origin = items.getOrNull(from - 1)?.optJSONObject("place")
        val destination = items.getOrNull(to - 1)?.optJSONObject("place")
        if (origin != null && destination != null) {
            val mode = when (segment.text("mode")) {
                "walk" -> "walk"
                "car" -> "car"
                else -> "traffic"
            }
            val point = DeparturePoint(origin.optDouble("lat"), origin.optDouble("lon"))
            if (point.lat.isFinite() && point.lon.isFinite() &&
                destination.optDouble("lat").isFinite() && destination.optDouble("lon").isFinite()) {
                TextButton({
                    val link = kakaoDirections(mode, origin.text("name"), point, destination)
                    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, link)) }
                }) { Text("$from → $to 구간 카카오맵 길찾기") }
            }
        }
    }
    SectionTitle("지도에 표시된 장소")
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        items.forEachIndexed { index, item ->
            VisitRow(index + 1, item.getJSONObject("place").text("name"), itemSummary(item)) { open(item) }
        }
    }
}
