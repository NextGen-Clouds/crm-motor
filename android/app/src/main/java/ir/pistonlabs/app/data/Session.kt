package ir.pistonlabs.app.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.store: DataStore<Preferences> by preferencesDataStore(name = "piston")

/** حساب واردشده (یک تعمیرگاه) و تنظیمات کوچک برنامه. توکن فقط روی همین گوشی است. */
data class Account(
    val host: String,
    val shopName: String,
    val token: String,
    val userName: String,
    val owner: Boolean,
    val perms: Perms = Perms(owner = owner),
    val roleLabel: String = "",
    val technician: String = "",
)

data class Prefs(
    val theme: String = "auto",          // auto | light | dark
    val lock: Boolean = false,           // قفل اثر انگشت
    val notify: Boolean = true,          // اعلان صبح (یادآوری‌ها و آماده تحویل)
    val events: Boolean = true,          // خبر فوری: مشتری برآورد را تأیید کرد، یا نوبت آنلاین خواست
    val evening: Boolean = true,         // خلاصه شب ساعت ۹ (فقط مدیر)
)

class Session(private val context: Context) {
    private object K {
        val host = stringPreferencesKey("host")
        val shop = stringPreferencesKey("shop")
        val token = stringPreferencesKey("token")
        val user = stringPreferencesKey("user")
        val owner = booleanPreferencesKey("owner")
        val theme = stringPreferencesKey("theme")
        val lock = booleanPreferencesKey("lock")
        val notify = booleanPreferencesKey("notify")
        val lastHost = stringPreferencesKey("last_host")
        val lastShop = stringPreferencesKey("last_shop")
        val dashboard = stringPreferencesKey("dashboard_cache")
        val phone = stringPreferencesKey("shop_phone")
        val lastOnline = longPreferencesKey("last_online")
        val subOk = booleanPreferencesKey("sub_ok")
        val events = booleanPreferencesKey("events")
        val eventsSince = stringPreferencesKey("events_since")
        val evening = booleanPreferencesKey("evening")
        val perms = stringPreferencesKey("perms")
        val roleLabel = stringPreferencesKey("role_label")
        val tech = stringPreferencesKey("technician")
        val watchedAt = longPreferencesKey("watched_at")
        val notifyHint = booleanPreferencesKey("notify_hint_closed")
    }

    private fun perms(p: Preferences, owner: Boolean): Perms =
        p[K.perms]?.let { runCatching { json.decodeFromString(Perms.serializer(), it) }.getOrNull() } ?: Perms(owner = owner)

    private fun savePerms(p: androidx.datastore.preferences.core.MutablePreferences, me: Me) {
        p[K.perms] = json.encodeToString(Perms.serializer(), me.user.perms.copy(owner = me.user.owner))
        p[K.roleLabel] = me.user.roleLabel
        p[K.tech] = me.user.technician?.name.orEmpty()
    }

    val account: Flow<Account?> = context.store.data.map { p ->
        val token = p[K.token]
        val host = p[K.host]
        if (token.isNullOrBlank() || host.isNullOrBlank()) null
        else (p[K.owner] ?: false).let { owner ->
            Account(host, p[K.shop] ?: "", token, p[K.user] ?: "", owner, perms(p, owner), p[K.roleLabel].orEmpty(),
                p[K.tech].orEmpty())
        }
    }

    val prefs: Flow<Prefs> = context.store.data.map { p ->
        Prefs(theme = p[K.theme] ?: "auto", lock = p[K.lock] ?: false, notify = p[K.notify] ?: true,
            events = p[K.events] ?: true, evening = p[K.evening] ?: true)
    }

    /** آخرین تعمیرگاهی که انتخاب شد (برای ورود دوباره) */
    val lastShop: Flow<ShopRef?> = context.store.data.map { p ->
        val host = p[K.lastHost]
        if (host.isNullOrBlank()) null else ShopRef(slug = host.substringBefore("."), host = host, name = p[K.lastShop] ?: "")
    }

    suspend fun current(): Account? = account.first()

    suspend fun signIn(host: String, me: Me) {
        context.store.edit { p ->
            p[K.host] = host
            p[K.shop] = me.shop.name
            p[K.token] = me.token ?: ""
            p[K.user] = me.user.name.ifBlank { me.user.username }
            p[K.owner] = me.user.owner
            savePerms(p, me)
            p[K.lastHost] = host
            p[K.lastShop] = me.shop.name
            p[K.phone] = me.shop.phone
            p[K.lastOnline] = System.currentTimeMillis()
            p[K.subOk] = me.subscription?.status != "expired"
            p.remove(K.eventsSince)
        }
    }

    suspend fun updateMe(me: Me) {
        context.store.edit { p ->
            p[K.shop] = me.shop.name
            p[K.user] = me.user.name.ifBlank { me.user.username }
            p[K.owner] = me.user.owner
            savePerms(p, me)
            p[K.phone] = me.shop.phone
            p[K.subOk] = me.subscription?.status != "expired"
        }
    }

    suspend fun shopPhone(): String = context.store.data.first()[K.phone].orEmpty()

    // ---------- کار بدون اینترنت (محدود) ----------

    @Volatile private var onlineWritten = 0L

    /** هر پاسخ موفق سرور؛ هر یک دقیقه یک بار نوشته می‌شود */
    suspend fun markOnline() {
        val now = System.currentTimeMillis()
        if (now - onlineWritten < 60_000) return
        onlineWritten = now
        context.store.edit { it[K.lastOnline] = now }
    }

    suspend fun markExpired() = context.store.edit { it[K.subOk] = false }

    /**
     * بدون اینترنت فقط تا [OFFLINE_WINDOW] بعد از آخرین اتصال، و فقط اگر آن موقع اشتراک معتبر بوده.
     * (سرور موقع ارسال دوباره همه چیز را بررسی می‌کند؛ این فقط جلوی کار طولانی بدون اینترنت را می‌گیرد.)
     */
    suspend fun offlineAllowed(now: Long = System.currentTimeMillis()): Boolean {
        val p = context.store.data.first()
        val last = p[K.lastOnline] ?: return false
        return (p[K.subOk] ?: false) && now - last in 0..OFFLINE_WINDOW
    }

    suspend fun setEvents(value: Boolean) = context.store.edit { it[K.events] = value }
    suspend fun setEvening(value: Boolean) = context.store.edit { it[K.evening] = value }
    suspend fun eventsSince(): String? = context.store.data.first()[K.eventsSince]
    suspend fun setEventsSince(value: String) = context.store.edit { it[K.eventsSince] = value; it[K.watchedAt] = System.currentTimeMillis() }

    /** آخرین باری که بررسی خبرها در پس‌زمینه واقعاً انجام شد (برای «اعلان‌ها نمی‌آید؟») */
    suspend fun watchedAt(): Long = context.store.data.first()[K.watchedAt] ?: 0
    suspend fun notifyHintClosed(): Boolean = context.store.data.first()[K.notifyHint] ?: false
    suspend fun closeNotifyHint(closed: Boolean = true) = context.store.edit { it[K.notifyHint] = closed }

    companion object {
        const val OFFLINE_WINDOW = 48L * 3600 * 1000
    }

    suspend fun signOut() {
        context.store.edit { p ->
            p.remove(K.token); p.remove(K.host); p.remove(K.user); p.remove(K.owner); p.remove(K.dashboard)
            p.remove(K.perms); p.remove(K.roleLabel); p.remove(K.tech)
            p.remove(K.phone); p.remove(K.lastOnline); p.remove(K.subOk); p.remove(K.eventsSince)
        }
    }

    suspend fun setTheme(value: String) = context.store.edit { it[K.theme] = value }
    suspend fun setLock(value: Boolean) = context.store.edit { it[K.lock] = value }
    suspend fun setNotify(value: Boolean) = context.store.edit { it[K.notify] = value }

    /** آخرین داشبورد برای باز شدن فوری برنامه و ویجت */
    suspend fun cacheDashboard(json: String) = context.store.edit { it[K.dashboard] = json }
    suspend fun cachedDashboard(): String? = context.store.data.first()[K.dashboard]
}
