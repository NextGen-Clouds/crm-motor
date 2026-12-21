package ir.pistonlabs.app.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.Clear
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material.icons.rounded.PersonSearch
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.data.CustomerRow
import ir.pistonlabs.app.data.JobBrief
import ir.pistonlabs.app.data.Page
import ir.pistonlabs.app.ui.components.Avatar
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.EmptyState
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.JobCard
import ir.pistonlabs.app.ui.components.LoadingList
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.launch

/** فهرست صفحه‌به‌صفحه با جستجو، کشیدن برای تازه شدن و بارگذاری بیشتر در انتها */
class Paged<T>(private val fetch: suspend (q: String, page: Int) -> Page<T>) {
    val items = mutableStateListOf<T>()
    var loading by mutableStateOf(true)
    var refreshing by mutableStateOf(false)
    var error by mutableStateOf<ApiException?>(null)
    var page by mutableIntStateOf(0)
    var pages by mutableIntStateOf(1)
    var count by mutableIntStateOf(0)

    suspend fun reload(q: String, pull: Boolean = false) {
        if (pull) refreshing = true else loading = items.isEmpty()
        runCatching { fetch(q, 1) }
            .onSuccess { p -> items.clear(); items.addAll(p.results); page = 1; pages = p.pages; count = p.count; error = null }
            .onFailure { error = it.asApi() }
        loading = false; refreshing = false
    }

    suspend fun more(q: String) {
        if (loading || page >= pages) return
        loading = true
        runCatching { fetch(q, page + 1) }
            .onSuccess { p -> items.addAll(p.results); page = p.page; pages = p.pages }
            .onFailure { error = it.asApi() }
        loading = false
    }
}

@Composable
fun SearchField(value: String, onChange: (String) -> Unit, placeholder: String, modifier: Modifier = Modifier) {
    OutlinedTextField(
        value = value, onValueChange = onChange, modifier = modifier.fillMaxWidth(), singleLine = true,
        placeholder = { Text(placeholder, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        leadingIcon = { Icon(Icons.Rounded.Search, null) },
        trailingIcon = { if (value.isNotEmpty()) IconButton(onClick = { onChange("") }) { Icon(Icons.Rounded.Clear, "پاک کردن") } },
        shape = RoundedCornerShape(16.dp),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        colors = OutlinedTextFieldDefaults.colors(
            unfocusedContainerColor = LocalExtra.current.card, focusedContainerColor = LocalExtra.current.card,
            unfocusedBorderColor = LocalExtra.current.line,
        ),
    )
}

private val BUCKETS = listOf("open" to "داخل تعمیرگاه", "progress" to "در حال کار", "ready" to "آماده تحویل", "delivered" to "تحویل‌شده")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobsScreen(c: Container, nav: Nav, bucket: String, onBucket: (String) -> Unit) {
    var query by rememberSaveable { mutableStateOf("") }
    val list = remember(bucket) { Paged<JobBrief> { q, p -> c.api.jobs(bucket, q, p) } }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()

    LaunchedEffect(bucket, query) {
        if (query.isNotEmpty()) delay(350)
        list.reload(query)
    }
    LoadMore(listState, list.items.size) { list.more(query) }

    Column(Modifier.fillMaxSize()) {
        PistonTopBar("کارهای تعمیرگاه", subtitle = if (list.count > 0) "${Fa.digits(list.count)} کار" else null)
        SearchField(query, { query = it }, "نام، موبایل، پلاک یا شماره کار", Modifier.padding(horizontal = 16.dp))
        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(BUCKETS) { (code, label) ->
                FilterChip(
                    selected = bucket == code, onClick = { onBucket(code) }, label = { Text(label) },
                    colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = MaterialTheme.colorScheme.primary,
                        selectedLabelColor = MaterialTheme.colorScheme.onPrimary,
                    ),
                )
            }
        }
        PullToRefreshBox(isRefreshing = list.refreshing, onRefresh = { scope.launch { list.reload(query, pull = true) } },
            modifier = Modifier.fillMaxSize()) {
            when {
                list.loading && list.items.isEmpty() -> LoadingList()
                list.error != null && list.items.isEmpty() -> ErrorState(list.error!!, { scope.launch { list.reload(query) } })
                list.items.isEmpty() -> EmptyState(Icons.Rounded.Build,
                    if (query.isBlank()) "کاری در این بخش نیست" else "چیزی پیدا نشد",
                    if (query.isBlank()) "موتور تازه را با دکمه «پذیرش» ثبت کنید." else "جستجو را کوتاه‌تر کنید.")
                else -> LazyColumn(state = listState, contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 24.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxSize()) {
                    items(list.items, key = { it.id }) { job -> JobCard(job, onClick = { nav.job(job.id) }) }
                    if (list.page < list.pages) item { Footer() }
                }
            }
        }
    }
}

@Composable
private fun Footer() {
    Box(Modifier.fillMaxWidth().padding(16.dp), contentAlignment = Alignment.Center) {
        CircularProgressIndicator(Modifier.size(28.dp), strokeWidth = 3.dp)
    }
}

@Composable
fun LoadMore(state: androidx.compose.foundation.lazy.LazyListState, size: Int, onMore: suspend () -> Unit) {
    val nearEnd by remember(size) {
        derivedStateOf { (state.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0) >= size - 4 && size > 0 }
    }
    LaunchedEffect(state, size) {
        snapshotFlow { nearEnd }.distinctUntilChanged().filter { it }.collect { onMore() }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CustomersScreen(c: Container, nav: Nav) {
    var query by rememberSaveable { mutableStateOf("") }
    val list = remember { Paged<CustomerRow> { q, p -> c.api.customers(q, p) } }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    val context = LocalContext.current

    LaunchedEffect(query) {
        if (query.isNotEmpty()) delay(350)
        list.reload(query)
    }
    LoadMore(listState, list.items.size) { list.more(query) }

    Column(Modifier.fillMaxSize()) {
        PistonTopBar("مشتریان", subtitle = if (list.count > 0) "${Fa.digits(list.count)} مشتری" else null)
        SearchField(query, { query = it }, "نام، موبایل یا پلاک", Modifier.padding(horizontal = 16.dp).padding(bottom = 10.dp))
        PullToRefreshBox(isRefreshing = list.refreshing, onRefresh = { scope.launch { list.reload(query, pull = true) } },
            modifier = Modifier.fillMaxSize()) {
            when {
                list.loading && list.items.isEmpty() -> LoadingList()
                list.error != null && list.items.isEmpty() -> ErrorState(list.error!!, { scope.launch { list.reload(query) } })
                list.items.isEmpty() -> EmptyState(if (query.isBlank()) Icons.Rounded.Groups else Icons.Rounded.PersonSearch,
                    if (query.isBlank()) "هنوز مشتری ثبت نشده" else "مشتری پیدا نشد",
                    if (query.isBlank()) "با اولین پذیرش، مشتری خودش ساخته می‌شود." else "",
                    action = if (query.isBlank()) "مشتری‌های قبلی از اکسل" else null,
                    onAction = { nav.web("/settings/import/customers/", "مشتری‌های قبلی از اکسل") })
                else -> LazyColumn(state = listState, contentPadding = PaddingValues(16.dp, 0.dp, 16.dp, 24.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxSize()) {
                    items(list.items, key = { it.id }) { row ->
                        CardBox(onClick = { nav.customer(row.id) }, padding = PaddingValues(12.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Avatar(row.display, key = row.phone)
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(row.display, style = MaterialTheme.typography.titleSmall, maxLines = 1)
                                    Text(
                                        listOf(Fa.digits(row.phone), row.bikes.joinToString("، ")).filter { it.isNotBlank() }.joinToString(" · "),
                                        style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    row.lastVisit?.let {
                                        Text("آخرین مراجعه: " + Jalali.relative(it.iso, it.fa), style = MaterialTheme.typography.labelSmall,
                                            color = LocalExtra.current.muted)
                                    }
                                }
                                IconButton(onClick = { Intents.call(context, row.phone) }) {
                                    Icon(Icons.Rounded.Call, "تماس", tint = MaterialTheme.colorScheme.primary)
                                }
                            }
                        }
                    }
                    if (list.page < list.pages) item { Footer() }
                }
            }
        }
    }
}
