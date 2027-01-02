package bg.novacom.polarh10

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Canvas
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextUtils
import android.text.style.ForegroundColorSpan
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** Екранът: зелен текст на черно, като старите терминали. Само показва това, което EcgService е сметнал. */
class MainActivity : Activity() {

    private val G = 0xFF33FF33.toInt()
    private val DIM = 0xFF1FAE1F.toInt()
    private val Y = 0xFFFFD21F.toInt()
    private val RED = 0xFFFF5A4F.toInt()
    private val BG = 0xFF020A02.toInt()
    private val MATCH = LinearLayout.LayoutParams.MATCH_PARENT
    private val WRAP = LinearLayout.LayoutParams.WRAP_CONTENT

    private lateinit var font: Typeface
    private val ui = Handler(Looper.getMainLooper())
    private var page = "main"
    private var src = "h10"                               // кой сензор показва главният екран: h10, ms (Movesense) или o2 (пръстен за кислород)
    private lateinit var vS3: TextView
    private lateinit var vO2Btn: TextView
    private lateinit var vO2Conn: TextView
    private lateinit var vO2Big: TextView
    private lateinit var vO2Pulse: TextView
    private lateinit var vO2Info: TextView
    private lateinit var vO2Stats: TextView
    private lateinit var vO2Last: TextView
    private lateinit var o2Graph: O2View
    private var o2Hist = JSONArray()                      // записите от пръстена в паметта на телефона, най-новите първи
    private var o2HistIdx = 0
    private var o2HistState = ""                          // "" | "зареждам" | съобщение за грешка
    private lateinit var vHistInfo: TextView
    private lateinit var vHistList: TextView
    private lateinit var histGraph: O2View
    private lateinit var vS1: TextView
    private lateinit var vS2: TextView
    private lateinit var vSrcBtn: TextView
    private lateinit var vMsBtn: TextView
    private var shownEvents = ""
    private var stripIdx = 0                              // коя лента се гледа (0 = най-новата)
    private var stripAnalysis = false
    private var shownStrips = ""
    private lateinit var vStripTitle: TextView
    private lateinit var vStripInfo: TextView
    private lateinit var strip: StripView

    private lateinit var vTime: TextView
    private lateinit var vVer: TextView
    private lateinit var vConn: TextView
    private lateinit var vStrap: TextView
    private lateinit var vPose: TextView
    private lateinit var vPulse: TextView
    private lateinit var vRhythm: TextView
    private lateinit var vBurden: TextView
    private lateinit var vSub: TextView
    private lateinit var vC1: TextView
    private lateinit var vC2: TextView
    private lateinit var vC3: TextView
    private lateinit var vC4: TextView
    private lateinit var vQt: TextView
    private lateinit var vCi: TextView
    private lateinit var vLast: TextView
    private lateinit var vEvents: TextView
    private lateinit var vStop: TextView
    private lateinit var ecg: EcgView
    private lateinit var pulse: PulseView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        src = getSharedPreferences("cfg", 0).getString("src", "h10") ?: "h10"
        font = try { resources.getFont(bg.novacom.polarh10.R.font.handjet) } catch (_: Throwable) { Typeface.MONOSPACE }
        buildUi()
        if (missing().isEmpty()) startEcg() else requestPermissions(missing().toTypedArray(), 1)
    }

    private fun missing(): List<String> {
        val want = ArrayList<String>()
        if (Build.VERSION.SDK_INT >= 31) { want.add(Manifest.permission.BLUETOOTH_SCAN); want.add(Manifest.permission.BLUETOOTH_CONNECT) }
        else want.add(Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) want.add(Manifest.permission.POST_NOTIFICATIONS)
        return want.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        val need = missing().filter { it != Manifest.permission.POST_NOTIFICATIONS }
        if (need.isEmpty()) startEcg() else Toast.makeText(this, "Без разрешение за Bluetooth не мога да намеря колана.", Toast.LENGTH_LONG).show()
    }

    private fun startEcg() {
        if (!EcgService.running) ContextCompat.startForegroundService(this, Intent(this, EcgService::class.java))
        askBattery()
    }

    /** За запис цяла нощ: телефонът не бива да приспива приложението. Пита се, докато не е разрешено. */
    private fun askBattery() {
        try {
            val pm = getSystemService(PowerManager::class.java)
            if (!pm.isIgnoringBatteryOptimizations(packageName)) {
                startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
            }
        } catch (_: Throwable) { }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        buildUi()
        refresh()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (page != "main") show("main") else super.onBackPressed()
    }

    private fun show(p: String) { page = p; shownEvents = ""; buildUi(); refresh() }

    override fun onResume() { super.onResume(); ui.post(loop) }
    override fun onPause() { super.onPause(); ui.removeCallbacks(loop) }

    private val loop = object : Runnable {
        override fun run() { refresh(); ui.postDelayed(this, 500) }
    }

    // ---------- изграждане на екрана ----------
    private fun dp(v: Float): Int = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics).toInt()

    /** Размерите са в dp (не следват увеличения шрифт на телефона), за да не се разместват редовете. */
    private fun tv(text: String, size: Float, color: Int): TextView {
        val t = TextView(this)
        t.text = text; t.setTextColor(color); t.typeface = font
        t.setTextSize(TypedValue.COMPLEX_UNIT_DIP, size); t.letterSpacing = 0.05f; t.includeFontPadding = false
        return t
    }

    private fun sep(): View {
        val v = object : View(this) {
            val p = Paint().apply { color = DIM; style = Paint.Style.STROKE; strokeWidth = dp(1f).toFloat(); pathEffect = DashPathEffect(floatArrayOf(dp(4f).toFloat(), dp(3f).toFloat()), 0f) }
            override fun onDraw(c: Canvas) { c.drawLine(0f, height / 2f, width.toFloat(), height / 2f, p) }
        }
        v.setLayerType(View.LAYER_TYPE_SOFTWARE, null)
        v.layoutParams = LinearLayout.LayoutParams(MATCH, dp(11f))
        return v
    }

    private fun row(parent: LinearLayout, label: String, size: Float = 20f): TextView {
        val r = LinearLayout(this); r.orientation = LinearLayout.HORIZONTAL; r.gravity = Gravity.BOTTOM
        val l = tv(label, 20f, DIM); l.layoutParams = LinearLayout.LayoutParams(dp(76f), WRAP)
        val v = tv("-", size, G); v.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        r.addView(l); r.addView(v); parent.addView(r)
        return v
    }

    private fun pair(parent: LinearLayout): Pair<TextView, TextView> {
        val r = LinearLayout(this); r.orientation = LinearLayout.HORIZONTAL
        val a = tv("", 20f, G); a.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f); a.maxLines = 1
        val b = tv("", 20f, G); b.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f); b.maxLines = 1
        r.addView(a); r.addView(b); parent.addView(r)
        return Pair(a, b)
    }

    private fun button(text: String, onClick: () -> Unit): TextView {
        val b = tv(text, 19f, G); b.gravity = Gravity.CENTER; b.maxLines = 1
        b.setAutoSizeTextTypeUniformWithConfiguration(11, 19, 1, TypedValue.COMPLEX_UNIT_DIP)
        val bgd = GradientDrawable(); bgd.setColor(BG); bgd.setStroke(dp(1f), G); b.background = bgd
        b.setPadding(dp(4f), 0, dp(4f), 0)
        val lp = LinearLayout.LayoutParams(0, dp(48f), 1f); lp.marginEnd = dp(6f); lp.topMargin = dp(6f); b.layoutParams = lp
        b.isClickable = true; b.setOnClickListener { onClick() }
        return b
    }

    private fun column(): LinearLayout {
        val c = LinearLayout(this); c.orientation = LinearLayout.VERTICAL
        return c
    }

    private fun header(root: LinearLayout, title: String) {
        val head = LinearLayout(this); head.orientation = LinearLayout.HORIZONTAL
        val t = tv(title, 20f, G); t.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        vTime = tv("", 20f, G)
        head.addView(t); head.addView(vTime); root.addView(head)
    }

    private fun buildUi() {
        when (page) { "events" -> buildEvents(); "sensors" -> buildSensors(); "strips" -> buildStrips(); "o2hist" -> buildO2Hist(); else -> if (o2View()) buildO2() else buildMain() }
    }

    private fun buildMain() {
        val cfg = resources.configuration
        // две колони: легнал телефон, таблет или разгънат сгъваем телефон (широк екран)
        val land = cfg.orientation == Configuration.ORIENTATION_LANDSCAPE || cfg.screenWidthDp >= 600
        val big = cfg.screenWidthDp >= 600 && cfg.screenHeightDp >= 600
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))

        header(root, "POLAR H10 ЕКГ")
        vVer = tv("", 17f, DIM); vVer.maxLines = 2; root.addView(vVer)
        root.addView(sep())

        val left = column(); val right = column()

        vConn = row(left, "ВРЪЗКА"); vStrap = row(left, "КОЛАН"); vPose = row(left, "ПОЗА")
        vConn.maxLines = 3; vStrap.maxLines = 2
        left.addView(sep())
        vPulse = row(left, "ПУЛС", 40f); vRhythm = row(left, "РИТЪМ")
        left.addView(sep())
        val br = LinearLayout(this); br.orientation = LinearLayout.HORIZONTAL; br.gravity = Gravity.BOTTOM
        val bl = tv("ТОВАР", 20f, DIM); bl.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        vBurden = tv("- %", 66f, G); vBurden.gravity = Gravity.END
        br.addView(bl); br.addView(vBurden); left.addView(br)
        vSub = tv("", 18f, G); vSub.maxLines = 1; left.addView(vSub)
        left.addView(sep())
        val p1 = pair(left); vC1 = p1.first; vC2 = p1.second
        val p2 = pair(left); vC3 = p2.first; vC4 = p2.second
        vQt = tv("", 18f, G); vQt.maxLines = 1; left.addView(vQt)
        vCi = tv("", 18f, G); vCi.maxLines = 1; left.addView(vCi)

        ecg = EcgView(this, G); ecg.layoutParams = LinearLayout.LayoutParams(MATCH, dp(if (big) 170f else if (land) 80f else 70f))
        if (!land) right.addView(sep())
        right.addView(ecg)
        right.addView(sep())
        right.addView(tv("ПУЛС ВЪВ ВРЕМЕТО (УДАРА В МИНУТА)", 17f, DIM))
        pulse = PulseView(this, G, DIM, Y, font, dp(1f).toFloat())
        pulse.layoutParams = LinearLayout.LayoutParams(MATCH, dp(if (big) 220f else 120f), 1f)
        right.addView(pulse)
        right.addView(sep())
        vLast = tv("", 18f, G); vLast.maxLines = 1; vLast.ellipsize = TextUtils.TruncateAt.END
        right.addView(vLast)

        val btns = LinearLayout(this); btns.orientation = LinearLayout.HORIZONTAL
        vStop = button("[ СТОП ]") { toggle() }
        btns.addView(vStop)
        btns.addView(button("[ СЪБИТИЯ ]") { show("events") })
        btns.addView(button("[ ЗАПИСИ ]") { share() })
        btns.addView(button("[ СЕНЗОРИ ]") { show("sensors") })
        right.addView(btns)
        val foot = tv("ВЪПРОСИ: support@novacom.bg", 15f, DIM); foot.gravity = Gravity.CENTER; foot.maxLines = 1; foot.setPadding(0, dp(6f), 0, 0)
        right.addView(foot)

        if (land) {
            val body = LinearLayout(this); body.orientation = LinearLayout.HORIZONTAL
            left.layoutParams = LinearLayout.LayoutParams(0, MATCH, 1f).also { it.marginEnd = dp(18f) }
            right.layoutParams = LinearLayout.LayoutParams(0, MATCH, 1f)
            body.addView(left); body.addView(right)
            body.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            root.addView(body)
        } else {
            left.layoutParams = LinearLayout.LayoutParams(MATCH, WRAP)
            right.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            root.addView(left); root.addView(right)
        }
        // ако съдържанието не се побира (малък екран, дълъг надпис) - целият екран се плъзга, вместо да се реже
        val outer = ScrollView(this); outer.isFillViewport = true; outer.setBackgroundColor(BG)
        outer.addView(root, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT))
        setContentView(outer)
    }

    /** Отделна страница с всички събития от записа, най-новите отгоре; плъзга се. */
    private fun buildEvents() {
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))
        header(root, "СЪБИТИЯ")
        root.addView(sep())
        vEvents = tv("", 20f, G); vEvents.setLineSpacing(dp(3f).toFloat(), 1f)
        val sc = ScrollView(this); sc.addView(vEvents)
        sc.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
        root.addView(sc)
        root.addView(sep())
        val legend = tv("ЗЕЛЕНО СПОКОЙНО · ЖЪЛТО ВНИМАНИЕ · ЧЕРВЕНО ЗА ЛЕКАРЯ", 15f, DIM); legend.gravity = Gravity.CENTER
        root.addView(legend)
        val btns = LinearLayout(this); btns.orientation = LinearLayout.HORIZONTAL
        btns.addView(button("[ ЛЕНТИ ]") { stripIdx = 0; stripAnalysis = false; show("strips") })
        btns.addView(button("[ НАЗАД ]") { show("main") })
        root.addView(btns)
        setContentView(root)
    }

    /** Страница "Ленти": 12 секунди ЕКГ около всяка тревога, с етикетите на ударите и бутон за оценка дали е смущение. */
    private fun buildStrips() {
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))
        header(root, "ЛЕНТИ НА ТРЕВОГИТЕ")
        root.addView(sep())
        vStripTitle = tv("", 20f, G); vStripTitle.setLineSpacing(dp(3f).toFloat(), 1f)
        root.addView(vStripTitle)
        strip = StripView(this, G, DIM, Y, RED, font, resources.displayMetrics.density)
        strip.layoutParams = LinearLayout.LayoutParams(MATCH, dp(170f)).also { it.topMargin = dp(6f) }
        root.addView(strip)
        root.addView(sep())
        vStripInfo = tv("", 18f, G); vStripInfo.setLineSpacing(dp(3f).toFloat(), 1f)
        val sc = ScrollView(this); sc.addView(vStripInfo)
        sc.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
        root.addView(sc)
        root.addView(sep())
        val b1 = LinearLayout(this); b1.orientation = LinearLayout.HORIZONTAL
        b1.addView(button("[ < ПО-НОВА ]") { if (stripIdx > 0) { stripIdx--; stripAnalysis = false; shownStrips = ""; refresh() } })
        b1.addView(button("[ АНАЛИЗИРАЙ ]") { stripAnalysis = true; shownStrips = ""; refresh() })
        b1.addView(button("[ ПО-СТАРА > ]") { stripIdx++; stripAnalysis = false; shownStrips = ""; refresh() })
        root.addView(b1)
        val b2 = LinearLayout(this); b2.orientation = LinearLayout.HORIZONTAL
        b2.addView(button("[ НАЗАД ]") { show("events") })
        root.addView(b2)
        setContentView(root)
    }

    private fun refreshStrips() {
        val raw = EcgService.stripsJson
        val key = raw.hashCode().toString() + ":" + stripIdx + ":" + stripAnalysis
        if (key == shownStrips) return
        shownStrips = key
        val arr = try { JSONArray(raw) } catch (_: Throwable) { JSONArray() }
        if (arr.length() == 0) {
            vStripTitle.text = "НЯМА ТРЕВОГИ В ТОЗИ ЗАПИС"; vStripTitle.setTextColor(G)
            vStripInfo.text = "ЛЕНТА СЕ ПАЗИ ЗА ВСЯКА ДВОЙКА, СЕРИЯ, ПАУЗА, УДАР В УЯЗВИМА ЗОНА И ДЪЛЪГ QTC."
            strip.set(IntArray(0), FloatArray(0), arrayOf(), 0f, 130); return
        }
        if (stripIdx >= arr.length()) stripIdx = arr.length() - 1
        val o = arr.optJSONObject(stripIdx) ?: return
        val kind = o.optString("kind"); val gone = o.optBoolean("withdrawn")
        vStripTitle.text = ((stripIdx + 1).toString() + " ОТ " + arr.length() + " · " + o.optString("t") + "  " + kind + (if (gone) "  (ОТМЕНЕНА ОТ ПРОГРАМАТА)" else "")).uppercase()
        vStripTitle.setTextColor(if (gone) Y else colorOf(kind))
        val e = o.optJSONArray("ecg") ?: JSONArray(); val d = IntArray(e.length()) { e.optInt(it) }
        val bs = o.optJSONArray("beats") ?: JSONArray()
        val offs = FloatArray(bs.length()) { (bs.optJSONArray(it)?.optDouble(0) ?: 0.0).toFloat() }
        val labs = Array(bs.length()) { bs.optJSONArray(it)?.optString(1) ?: "" }
        strip.set(d, offs, labs, o.optDouble("ev_off").toFloat(), o.optInt("hz", 130))
        val sb = StringBuilder()
        val det = o.optString("detail"); if (det.isNotEmpty()) sb.append(det.uppercase()).append("\n")
        sb.append("ЛЕНТА 12 СЕК · ЧЕРТАТА Е МОМЕНТЪТ НА ТРЕВОГАТА\nН НОРМАЛЕН · С СЛАБ · Р РАНЕН · ? НЕЯСЕН\n")
        if (stripAnalysis) {
            sb.append("\nОЦЕНКА: ").append(o.optString("verdict").uppercase()).append("\n")
            val why = o.optJSONArray("why") ?: JSONArray()
            for (i in 0 until why.length()) sb.append("· ").append(why.optString(i).uppercase()).append("\n")
            val pose = o.optString("pose")
            if (pose.isNotEmpty()) sb.append("ПОЗА: ").append(pose.uppercase()).append(" · ДВИЖЕНИЕ ").append(o.optInt("move")).append(" MG\n")
            sb.append("\nОРИЕНТИР ОТ ЕДНО ОТВЕЖДАНЕ, НЕ ДИАГНОЗА. ЛЕНТИТЕ ВЛИЗАТ В ЗАПИСА ОТ [ ЗАПИСИ ].")
        } else sb.append("\nНАТИСНИ [ АНАЛИЗИРАЙ ] ЗА ОЦЕНКА ДАЛИ Е СМУЩЕНИЕ.")
        vStripInfo.text = sb
    }

    /** Страница "Сензори": двата сензора един до друг, включване на втория и избор кой да се вижда на главния екран. */
    private fun buildSensors() {
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))
        header(root, "СЕНЗОРИ")
        root.addView(sep())
        val land = resources.configuration.screenWidthDp >= 600
        val body = LinearLayout(this); body.orientation = if (land) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
        vS1 = tv("", 20f, G); vS1.setLineSpacing(dp(3f).toFloat(), 1f)
        vS2 = tv("", 20f, G); vS2.setLineSpacing(dp(3f).toFloat(), 1f)
        vS3 = tv("", 20f, G); vS3.setLineSpacing(dp(3f).toFloat(), 1f)
        if (land) {
            vS1.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f).also { it.marginEnd = dp(18f) }
            vS2.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f).also { it.marginEnd = dp(18f) }
            vS3.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
            body.addView(vS1); body.addView(vS2); body.addView(vS3)
        } else {
            body.addView(vS1); body.addView(sep()); body.addView(vS2); body.addView(sep()); body.addView(vS3)
        }
        val sc = ScrollView(this); sc.addView(body)
        sc.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
        root.addView(sc)
        root.addView(sep())
        val note = tv("MOVESENSE: ВРЪЗКАТА ОЩЕ НЕ Е ПРОВЕРЕНА НА ИСТИНСКИ СЕНЗОР. ВСЕКИ СЕНЗОР БРОИ ОТДЕЛНО. ПРЕДИ O2RING ЗАТВОРИ VIHEALTH. [ ЗАПИСИ ] ПРАЩА ФАЙЛОВЕТЕ НА ВСИЧКИ ВКЛЮЧЕНИ СЕНЗОРИ.", 15f, DIM); note.gravity = Gravity.CENTER
        root.addView(note)
        val b1 = LinearLayout(this); b1.orientation = LinearLayout.HORIZONTAL
        vMsBtn = button("") { toggleMs() }
        vO2Btn = button("") { toggleO2() }
        vSrcBtn = button("") {                               // екраните се въртят: Polar H10 -> Movesense -> O2 (само включените)
            val order = listOf("h10", "ms", "o2"); var i = order.indexOf(src)
            for (k in 0 until 3) { i = (i + 1) % 3; if (order[i] == "h10" || (order[i] == "ms" && msWanted()) || (order[i] == "o2" && o2Wanted())) break }
            src = order[i]; getSharedPreferences("cfg", 0).edit().putString("src", src).apply(); refresh()
        }
        b1.addView(vMsBtn); b1.addView(vO2Btn)
        root.addView(b1)
        val b2 = LinearLayout(this); b2.orientation = LinearLayout.HORIZONTAL
        b2.addView(vSrcBtn)
        b2.addView(button("[ НАЗАД ]") { show("main") })
        val b3 = LinearLayout(this); b3.orientation = LinearLayout.HORIZONTAL
        b3.addView(button("[ O2: ИСТОРИЯ И ГРАФИКИ ]") { openO2Hist() })
        root.addView(b3)
        root.addView(b2)
        setContentView(root)
    }

    private fun sensorText(title: String, conn: String, bat: Int, batAt: String, json: String, on: Boolean): CharSequence {
        val o = try { JSONObject(json) } catch (_: Throwable) { JSONObject() }
        val sb = StringBuilder()
        sb.append(title).append("\n")
        sb.append("ВРЪЗКА     ").append(conn.uppercase()).append("\n")
        sb.append("БАТЕРИЯ    ").append(if (bat >= 0) "$bat%" + (if (batAt.isNotEmpty()) " ($batAt)" else "") else "-").append("\n")
        if (!on) { sb.append("ИЗКЛЮЧЕН"); return sb }
        if (!o.optBoolean("ready", false)) { sb.append("ПОДГОТОВКА ..."); return sb }
        sb.append("РИТЪМ      ").append(o.optString("rhythm").uppercase()).append("\n")
        sb.append("ПУЛС       ").append(if (o.isNull("pulse")) "-" else o.optInt("pulse").toString()).append("\n")
        sb.append("ТОВАР      ").append(String.format(Locale.US, "%.1f", o.optDouble("burden")).replace('.', ',')).append("%  (").append(o.optInt("weak")).append(" ОТ ").append(o.optInt("beats")).append(")\n")
        sb.append("5 МИН / 1 Ч  ").append(pc(o, "burden5")).append(" / ").append(pc(o, "burden60")).append("\n")
        sb.append("БИГЕМИНИЯ  ").append(pc(o, "bigeminy")).append("\n")
        sb.append("ДВОЙКИ / СЕРИИ  ").append(o.optInt("pairs")).append(" / ").append(o.optInt("runs")).append("\n")
        sb.append("QTc        ").append(if (o.isNull("qtc")) "-" else o.optInt("qtc").toString() + " MS").append("\n")
        val ci = o.optJSONObject("coupling"); sb.append("СЦЕПЛЕНИЕ  ").append(if (ci == null) "-" else ci.optInt("median").toString() + " MS").append("\n")
        sb.append("СЛЕД QT    ").append(if (o.isNull("qt_margin")) "-" else sgn(o.optInt("qt_margin")) + " MS").append(" · УЯЗВ. ЗОНА ").append(o.optInt("ront")).append("\n")
        if (o.has("lost_sec")) sb.append("ИЗГУБЕНИ   ").append(o.optDouble("lost_sec")).append(" СЕК\n")
        return sb
    }

    private fun refreshSensors() {
        vS1.text = sensorText("POLAR H10", EcgService.conn, EcgService.battery, EcgService.batteryAt, EcgService.stateJson, EcgService.running)
        vS1.setTextColor(if (EcgService.conn.startsWith("свързан")) G else Y)
        vS2.text = sensorText("MOVESENSE MD", EcgService.msConn, EcgService.msBattery, EcgService.msBatteryAt, EcgService.msStateJson, EcgService.msEnabled)
        vS2.setTextColor(if (!EcgService.msEnabled) DIM else if (EcgService.msConn.startsWith("свързан")) G else Y)
        vMsBtn.text = if (msWanted()) "[ MOVESENSE: ВКЛ ]" else "[ MOVESENSE: ИЗКЛ ]"
        vS3.text = o2Text()
        vS3.setTextColor(if (!EcgService.o2Enabled) DIM else if (EcgService.o2Conn.startsWith("свързан")) G else Y)
        vO2Btn.text = if (o2Wanted()) "[ O2RING: ВКЛ ]" else "[ O2RING: ИЗКЛ ]"
        vSrcBtn.text = if (src == "ms" && msWanted()) "[ ЕКРАН: MOVESENSE ]" else if (src == "o2" && o2Wanted()) "[ ЕКРАН: O2 ]" else "[ ЕКРАН: POLAR H10 ]"
    }

    private fun o2Wanted(): Boolean = if (EcgService.running) EcgService.o2Enabled else getSharedPreferences("cfg", 0).getBoolean("o2ring", false)

    /** Главният екран показва кислорода, когато е избран "ЕКРАН: O2" и пръстенът е включен. */
    private fun o2View(): Boolean = src == "o2" && o2Wanted()

    /** Включва или изключва търсенето на пръстена за кислород, без да се пипа записът от ЕКГ сензорите. */
    private fun toggleO2() {
        val on = !o2Wanted()
        getSharedPreferences("cfg", 0).edit().putBoolean("o2ring", on).apply()
        if (!EcgService.running) { Toast.makeText(this, "Ще се приложи при следващия СТАРТ.", Toast.LENGTH_SHORT).show(); return }
        try { startService(Intent(this, EcgService::class.java).setAction(if (on) EcgService.ACTION_O2_ON else EcgService.ACTION_O2_OFF)) } catch (_: Throwable) { }
        if (!on && src == "o2") { src = "h10"; getSharedPreferences("cfg", 0).edit().putString("src", src).apply() }
    }

    private fun o2Json(): JSONObject = try { JSONObject(EcgService.o2StateJson) } catch (_: Throwable) { JSONObject() }
    private fun num(o: JSONObject, k: String, unit: String = ""): String = if (o.isNull(k)) "-" else o.optInt(k).toString() + unit
    private fun dec(o: JSONObject, k: String, unit: String = ""): String = if (o.isNull(k)) "-" else String.format(Locale.US, "%.1f", o.optDouble(k)).replace('.', ',') + unit

    private fun o2Text(): CharSequence {
        val o = o2Json(); val sb = StringBuilder()
        sb.append("O2RING (КИСЛОРОД)\n")
        sb.append("ВРЪЗКА     ").append(EcgService.o2Conn.uppercase()).append("\n")
        sb.append("БАТЕРИЯ    ").append(if (o.optInt("battery", -1) >= 0) o.optInt("battery").toString() + "%" else "-").append("\n")
        if (!EcgService.o2Enabled) { sb.append("ИЗКЛЮЧЕН"); return sb }
        if (!o.optBoolean("ready", false)) { sb.append("ПОДГОТОВКА ..."); return sb }
        sb.append("КИСЛОРОД   ").append(num(o, "spo2", "%")).append("\n")
        sb.append("ПУЛС       ").append(num(o, "pulse")).append("\n")
        sb.append("СРЕДЕН / МИН  ").append(dec(o, "mean", "%")).append(" / ").append(num(o, "min", "%")).append("\n")
        sb.append("ПОД 90%    ").append(o.optInt("sec_lt90")).append(" СЕК\n")
        sb.append("СПАДОВЕ 4% НА ЧАС  ").append(dec(o, "odi4")).append("\n")
        sb.append("ПУЛС ПОД 48 (ОРИЕНТИР)  ").append(dec(o, "half_pulse_pct", "%")).append("\n")
        return sb
    }

    // ---------- история на кислорода ----------
    private fun openO2Hist() { o2HistIdx = 0; show("o2hist"); loadO2Hist() }

    /** Чете всички файлове от пръстена в паметта на телефона (във фон; готовите се смятат веднъж). */
    private fun loadO2Hist() {
        if (o2HistState == "зареждам") return
        o2HistState = "зареждам"
        val dir = (getExternalFilesDir(null) ?: filesDir).absolutePath
        Thread {
            try {
                if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
                val js = Python.getInstance().getModule("bridge_o2").callAttr("history", dir).toString()
                ui.post { o2Hist = JSONArray(js); o2HistState = ""; if (o2HistIdx >= o2Hist.length()) o2HistIdx = 0; if (page == "o2hist") refresh() }
            } catch (e: Throwable) { ui.post { o2HistState = "ГРЕШКА: " + (e.message ?: e.toString()); if (page == "o2hist") refresh() } }
        }.start()
    }

    private fun buildO2Hist() {
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))
        header(root, "O2 ИСТОРИЯ")
        root.addView(sep())
        vHistInfo = tv("", 18f, G); vHistInfo.setLineSpacing(dp(2f).toFloat(), 1f); root.addView(vHistInfo)
        histGraph = O2View(this, G, DIM, Y, font, dp(1f).toFloat())
        histGraph.layoutParams = LinearLayout.LayoutParams(MATCH, dp(250f))
        root.addView(histGraph)
        root.addView(sep())
        vHistList = tv("", 17f, G); vHistList.setLineSpacing(dp(2f).toFloat(), 1f)
        val sc = ScrollView(this); sc.addView(vHistList)
        sc.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
        root.addView(sc)
        root.addView(sep())
        val b1 = LinearLayout(this); b1.orientation = LinearLayout.HORIZONTAL
        b1.addView(button("[ < ПО-НОВ ]") { if (o2HistIdx > 0) { o2HistIdx--; refresh() } })
        b1.addView(button("[ ПО-СТАР > ]") { if (o2HistIdx < o2Hist.length() - 1) { o2HistIdx++; refresh() } })
        root.addView(b1)
        val b2 = LinearLayout(this); b2.orientation = LinearLayout.HORIZONTAL
        b2.addView(button("[ ОБНОВИ ]") { loadO2Hist() })
        b2.addView(button("[ ЗАПИСИ ]") { share() })
        b2.addView(button("[ НАЗАД ]") { show("main") })
        root.addView(b2)
        setContentView(root)
    }

    private fun histLine(o: JSONObject): String =
        o.optString("start").substring(5, 16).replace("-", ".") + "  " + (o.optInt("worn_min") / 60) + ":" + String.format(Locale.US, "%02d", o.optInt("worn_min") % 60) + " Ч  СР " +
            dec(o, "mean", "%") + "  МИН " + num(o, "min", "%") + "  СПАДОВЕ " + o.optInt("drops3") + " (" + dec(o, "odi4") + "/Ч)"

    private fun refreshO2Hist() {
        if (o2Hist.length() == 0) {
            vHistInfo.text = if (o2HistState == "зареждам") "ЧЕТА ЗАПИСИТЕ ..." else if (o2HistState.isNotEmpty()) o2HistState else "ОЩЕ НЯМА ЗАПИСИ ОТ ПРЪСТЕНА В ТОЗИ ТЕЛЕФОН."
            vHistList.text = ""; return
        }
        val o = o2Hist.optJSONObject(o2HistIdx) ?: return
        val sb = StringBuilder()
        sb.append((o2HistIdx + 1).toString()).append(" ОТ ").append(o2Hist.length()).append(" · ").append(o.optString("start").substring(0, 16)).append(" – ").append(o.optString("end").substring(11, 16))
        if (o.optBoolean("live")) sb.append("  (ТЕКУЩИЯТ)")
        sb.append("\nНОСЕН ").append(o.optInt("worn_min") / 60).append(" Ч ").append(o.optInt("worn_min") % 60).append(" МИН")
        sb.append("\nКИСЛОРОД: СРЕДЕН ").append(dec(o, "mean", "%")).append(" · НАЙ-НИСЪК ").append(num(o, "min", "%")).append(" · ПОД 90%: ").append(o.optInt("sec_lt90")).append(" СЕК")
        sb.append("\nСПАДОВЕ НА ЧАС: 4% ").append(dec(o, "odi4")).append(" · 3% ").append(dec(o, "odi3")).append("  (ОБЩО 4%: ").append(o.optInt("drops4")).append(")")
        val dp0 = o.optJSONObject("depth")
        if (dp0 != null) sb.append("\nСПАДОВЕ ПО ДЪЛБОЧИНА (ОБЩО ").append(o.optInt("drops3")).append("): 3%: ").append(dp0.optInt("3")).append(" · 4%: ").append(dp0.optInt("4")).append(" · 5–6%: ").append(dp0.optInt("5-6")).append(" · 7–9%: ").append(dp0.optInt("7-9")).append(" · 10%+: ").append(dp0.optInt("10+"))
        sb.append("\nПУЛС СРЕДЕН ").append(num(o, "pulse_mean")).append(" (").append(num(o, "pulse_min")).append("–").append(num(o, "pulse_max")).append(") · ПОД 48 (ОРИЕНТИР) ").append(dec(o, "half_pulse_pct", "%"))
        if (o2HistState == "зареждам") sb.append("\nОБНОВЯВАМ ...")
        vHistInfo.text = sb
        val sr = o.optJSONArray("series")
        if (sr != null) { val a = IntArray(sr.length()); for (i in 0 until sr.length()) a[i] = sr.optInt(i); val pr = o.optJSONArray("pulse_series"); val pa = IntArray(pr?.length() ?: 0); for (i in pa.indices) pa[i] = pr!!.optInt(i); histGraph.set(a, o.optInt("step", 10), pa) }
        val list = StringBuilder("ВСИЧКИ ЗАПИСИ (НАЧАЛО · НОСЕН · СРЕДЕН · НАЙ-НИСЪК · СПАДОВЕ ОБЩО И 4% НА ЧАС)\n")
        for (i in 0 until o2Hist.length()) { val x = o2Hist.optJSONObject(i) ?: continue; list.append(if (i == o2HistIdx) "> " else "  ").append(histLine(x)).append("\n") }
        list.append("\nСПАДОВЕТЕ СА ПО СОБСТВЕН МЕТОД И НЕ СА СРАВНИМИ С ДРУГИ УРЕДИ. ПРЕСЯВАНЕ, НЕ ДИАГНОЗА.")
        vHistList.text = list
    }

    /** Трети екран: кислород от пръстена. Не брои удари; "пулс под 48" е само ориентир за бигеминия. */
    private fun buildO2() {
        val cfg = resources.configuration
        val land = cfg.orientation == Configuration.ORIENTATION_LANDSCAPE || cfg.screenWidthDp >= 600
        val big = cfg.screenWidthDp >= 600 && cfg.screenHeightDp >= 600
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))
        header(root, "O2RING КИСЛОРОД")
        vVer = tv("", 17f, DIM); vVer.maxLines = 2; root.addView(vVer)
        root.addView(sep())
        val left = column(); val right = column()
        vO2Conn = row(left, "ВРЪЗКА"); vO2Conn.maxLines = 3
        left.addView(sep())
        val br = LinearLayout(this); br.orientation = LinearLayout.HORIZONTAL; br.gravity = Gravity.BOTTOM
        val bl = tv("КИСЛОРОД", 20f, DIM); bl.layoutParams = LinearLayout.LayoutParams(0, WRAP, 1f)
        vO2Big = tv("- %", 66f, G); vO2Big.gravity = Gravity.END
        br.addView(bl); br.addView(vO2Big); left.addView(br)
        vO2Pulse = row(left, "ПУЛС", 40f)
        vO2Info = tv("", 18f, G); vO2Info.maxLines = 1; left.addView(vO2Info)
        left.addView(sep())
        vO2Stats = tv("", 18f, G); vO2Stats.setLineSpacing(dp(2f).toFloat(), 1f); left.addView(vO2Stats)
        if (!land) right.addView(sep())
        right.addView(tv("КИСЛОРОД ВЪВ ВРЕМЕТО (%) · ЧЕРТАТА Е 90%", 17f, DIM))
        o2Graph = O2View(this, G, DIM, Y, font, dp(1f).toFloat())
        o2Graph.layoutParams = LinearLayout.LayoutParams(MATCH, dp(if (big) 300f else 210f), 1f)
        right.addView(o2Graph)
        right.addView(sep())
        vO2Last = tv("", 18f, G); vO2Last.maxLines = 1; vO2Last.ellipsize = TextUtils.TruncateAt.END
        right.addView(vO2Last)
        val btns = LinearLayout(this); btns.orientation = LinearLayout.HORIZONTAL
        vStop = button("[ СТОП ]") { toggle() }
        btns.addView(vStop)
        btns.addView(button("[ СЪБИТИЯ ]") { show("events") })
        btns.addView(button("[ ЗАПИСИ ]") { share() })
        btns.addView(button("[ СЕНЗОРИ ]") { show("sensors") })
        right.addView(btns)
        val btns2 = LinearLayout(this); btns2.orientation = LinearLayout.HORIZONTAL
        btns2.addView(button("[ ИСТОРИЯ И ГРАФИКИ ]") { openO2Hist() })
        right.addView(btns2)
        if (land) {
            val cols = LinearLayout(this); cols.orientation = LinearLayout.HORIZONTAL
            left.layoutParams = LinearLayout.LayoutParams(0, MATCH, 1f).also { it.marginEnd = dp(18f) }
            right.layoutParams = LinearLayout.LayoutParams(0, MATCH, 1f)
            cols.addView(left); cols.addView(right)
            cols.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            root.addView(cols)
        } else {
            val sc = ScrollView(this); val body = column(); body.addView(left); body.addView(right); sc.addView(body)
            sc.layoutParams = LinearLayout.LayoutParams(MATCH, 0, 1f)
            root.addView(sc)
        }
        setContentView(root)
    }

    private fun refreshO2() {
        vStop.text = if (EcgService.running) "[ СТОП ]" else "[ СТАРТ ]"
        val o = o2Json(); val c = EcgService.o2Conn
        val bat = if (o.optInt("battery", -1) >= 0) " · БАТ. " + o.optInt("battery") + "%" else ""
        val warn = o.optString("streams_warn")
        if (warn.isNotEmpty() && c.startsWith("свързан")) { vO2Conn.text = "● $warn"; vO2Conn.setTextColor(RED) }
        else { vO2Conn.text = (c + bat).uppercase(); vO2Conn.setTextColor(if (c.startsWith("свързан")) G else Y) }
        if (!o.optBoolean("ready", false)) { vVer.text = "ВЕРСИЯ 0.12.2 · " + (if (EcgService.running) "ПОДГОТОВКА ..." else "СПРЯНО"); return }
        val el = o.optInt("elapsed")
        vVer.text = String.format(Locale.US, "ВЕРСИЯ %s · ЗАПИС %02d:%02d:%02d · %.1f MB", o.optString("version"), el / 3600, el % 3600 / 60, el % 60, o.optLong("bytes") / 1048576.0)
        val worn = o.optBoolean("worn", true)
        if (!worn) { vO2Big.text = "НЕ Е НА ПРЪСТА"; vO2Big.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 24f); vO2Big.setTextColor(Y) }
        else if (o.optBoolean("calibrating")) { vO2Big.text = "МЕРИ ..."; vO2Big.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 30f); vO2Big.setTextColor(Y) }
        else {
            vO2Big.text = num(o, "spo2", " %"); vO2Big.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 66f)
            val v = o.optInt("spo2", 0); vO2Big.setTextColor(if (o.isNull("spo2")) Y else if (v < 90) RED else if (v < 94) Y else G)
        }
        vO2Pulse.text = if (o.isNull("pulse")) "-" else o.optInt("pulse").toString() + " /МИН"
        val p = o.optInt("pulse", 60); vO2Pulse.setTextColor(if (o.isNull("pulse")) Y else if (p < 48) Y else G)
        vO2Info.text = "ПЕРФУЗИЯ " + dec(o, "pi", "%") + "   ДВИЖЕНИЕ " + num(o, "motion") + (if (!o.isNull("pulse") && p < 48) "   ПУЛС ПОД 48: БИГЕМИНИЯ?" else "")
        vO2Stats.text = "СРЕДЕН " + dec(o, "mean", "%") + "   НАЙ-НИСЪК " + num(o, "min", "%") + "\n" +
            "ПОД 90%: " + o.optInt("sec_lt90") + " СЕК   НОСЕН " + o.optInt("worn_min") + " МИН\n" +
            "СПАДОВЕ НА ЧАС: 4% " + dec(o, "odi4") + " · 3% " + dec(o, "odi3") + "\n" +
            "ПУЛС ПОД 48 (ОРИЕНТИР ЗА БИГЕМИНИЯ) " + dec(o, "half_pulse_pct", "%")
        val ev = o.optJSONArray("events"); val e0 = if (ev != null && ev.length() > 0) ev.optJSONArray(0) else null
        if (e0 != null) { vO2Last.text = ("ПОСЛЕДНО: " + e0.optString(0) + " " + e0.optString(1)).uppercase(); vO2Last.setTextColor(if (e0.optString(1) == "нисък кислород") RED else G) } else vO2Last.text = ""
        val sr = o.optJSONArray("series")
        if (sr != null) { val a = IntArray(sr.length()); for (i in 0 until sr.length()) a[i] = sr.optInt(i); val pr = o.optJSONArray("pulse_series"); val pa = IntArray(pr?.length() ?: 0); for (i in pa.indices) pa[i] = pr!!.optInt(i); o2Graph.set(a, o.optInt("step", 10), pa) }
    }

    private fun msWanted(): Boolean = if (EcgService.running) EcgService.msEnabled else getSharedPreferences("cfg", 0).getBoolean("movesense", false)

    /** Включва или изключва търсенето на втория сензор, без да се пипа записът от Polar H10. */
    private fun toggleMs() {
        val on = !msWanted()
        getSharedPreferences("cfg", 0).edit().putBoolean("movesense", on).apply()
        if (!EcgService.running) { Toast.makeText(this, "Ще се приложи при следващия СТАРТ.", Toast.LENGTH_SHORT).show(); return }
        try { startService(Intent(this, EcgService::class.java).setAction(if (on) EcgService.ACTION_MS_ON else EcgService.ACTION_MS_OFF)) } catch (_: Throwable) { }
        if (!on && src == "ms") { src = "h10"; getSharedPreferences("cfg", 0).edit().putString("src", src).apply() }
    }

    // ---------- показване ----------
    private fun pc(o: JSONObject, k: String): String = if (o.isNull(k)) "-" else String.format(Locale.US, "%.1f", o.optDouble(k)).replace('.', ',') + "%"

    private val redKinds = listOf("тахикардия в покой", "внезапна тахикардия", "уязвима зона", "камерна тахикардия", "продължителна камерна тахикардия", "пауза", "дълъг QTc", "неравен ритъм", "предсърдно мъждене", "камерно мъждене", "лош сигнал", "прекъсване")
    private val calmKinds = listOf("начало на записа", "връзка с колана", "сигналът се върна", "поправка")
    private fun sgn(v: Int): String = if (v >= 0) "+$v" else v.toString()

    private fun colorOf(kind: String): Int = if (kind in redKinds) RED else if (kind in calmKinds) G else Y

    private fun refresh() {
        vTime.text = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        if (page == "events") { refreshEvents(); return }
        if (page == "sensors") { refreshSensors(); return }
        if (page == "strips") { refreshStrips(); return }
        if (page == "o2hist") { refreshO2Hist(); return }
        if (o2View()) { refreshO2(); return }
        vStop.text = if (EcgService.running) "[ СТОП ]" else "[ СТАРТ ]"
        val msView = src == "ms" && EcgService.msEnabled        // главният екран показва втория сензор
        val o = try { JSONObject(if (msView) EcgService.msStateJson else EcgService.stateJson) } catch (_: Throwable) { JSONObject() }
        val cConn = if (msView) EcgService.msConn else EcgService.conn
        val cBat = if (msView) EcgService.msBattery else EcgService.battery
        val cAt = if (msView) EcgService.msBatteryAt else EcgService.batteryAt
        val bat = if (cBat >= 0) " · БАТ. " + cBat + "%" + (if (cAt.isNotEmpty()) " ($cAt)" else "") else ""
        vConn.text = ((if (msView) "MOVESENSE: " else "") + cConn + bat).uppercase()
        vConn.setTextColor(if (cConn.startsWith("свързан")) G else Y)
        if (!o.optBoolean("ready", false)) {
            vVer.text = "ВЕРСИЯ 0.12.2 · " + (if (EcgService.running) "ПОДГОТОВКА ..." else "СПРЯНО")
            return
        }
        val el = o.optInt("elapsed"); val err = o.optString("err", "")
        vVer.text = String.format(Locale.US, "ВЕРСИЯ %s · ЗАПИС %02d:%02d:%02d · %.1f MB%s", o.optString("version"), el / 3600, el % 3600 / 60, el % 60, o.optLong("bytes") / 1048576.0, if (o.optBoolean("model")) "" else " · БЕЗ МОДЕЛ")
        if (err.isNotEmpty()) { vVer.text = "ГРЕШКА В СМЕТКИТЕ: $err"; vVer.setTextColor(RED) } else vVer.setTextColor(DIM)
        val lvl = o.optInt("strap_level")
        vStrap.text = o.optString("strap").uppercase(); vStrap.setTextColor(if (lvl == 0) G else if (lvl == 1) Y else RED)
        val pose = o.optString("pose")
        vPose.text = if (pose.isEmpty()) "-" else pose.uppercase()
        // Липсващ поток от който и да е включен сензор се пише на реда "ВРЪЗКА", в червено, независимо кой сензор се гледа.
        val w1 = try { JSONObject(EcgService.stateJson).optString("streams_warn") } catch (_: Throwable) { "" }
        val w2 = if (EcgService.msEnabled) (try { JSONObject(EcgService.msStateJson).optString("streams_warn") } catch (_: Throwable) { "" }) else ""
        val w3 = if (EcgService.o2Enabled) (try { JSONObject(EcgService.o2StateJson).optString("streams_warn") } catch (_: Throwable) { "" }) else ""
        val warn = listOf(if (w1.isNotEmpty()) "POLAR H10: $w1" else "", if (w2.isNotEmpty()) "MOVESENSE: $w2" else "", if (w3.isNotEmpty()) "O2RING: $w3" else "").filter { it.isNotEmpty() }.joinToString("\n")
        if (warn.isNotEmpty()) { vConn.text = "● $warn"; vConn.setTextColor(RED) }
        val bad = o.optBoolean("bad_signal")
        if (bad) { vPulse.text = "-"; vPulse.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 40f); vPulse.setTextColor(Y) }
        else if (o.optBoolean("ront_recent")) {              // числото остава видимо, за да не изглежда екранът застинал
            vPulse.text = (if (o.isNull("pulse")) "-" else o.optInt("pulse").toString() + " /МИН") + "  ● В УЯЗВИМА ЗОНА, ДА СЕ ПРОВЕРИ"
            vPulse.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 17f); vPulse.setTextColor(RED) }
        else if (o.optBoolean("irregular")) { vPulse.text = "● НЕРАВНОМЕРЕН ИМПУЛС"; vPulse.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 20f); vPulse.setTextColor(RED) }
        else {
            vPulse.text = if (o.isNull("pulse")) "-" else o.optInt("pulse").toString() + " /МИН"
            vPulse.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 40f)
            val p = o.optInt("pulse", 60); vPulse.setTextColor(if (p in 50..100) G else Y)
        }
        val rh = o.optString("rhythm")
        vRhythm.text = rh.uppercase()
        vRhythm.setTextColor(if (rh == "спокоен") G else if (rh.contains("мъждене") || rh == "лош сигнал") RED else Y)
        val b5 = if (o.isNull("burden5")) 0.0 else o.optDouble("burden5")
        vBurden.text = String.format(Locale.US, "%.1f", o.optDouble("burden", 0.0)).replace('.', ',') + " %"
        vBurden.setTextColor(if (o.optDouble("burden", 0.0) >= 10.0 || b5 >= 20.0) Y else G)
        vSub.text = "5 МИН " + pc(o, "burden5") + "   1 Ч " + pc(o, "burden60") + "   БИГЕМ. " + pc(o, "bigeminy")
        vC1.text = "СЛАБИ УДАРИ " + o.optInt("weak"); vC2.text = "ВСИЧКИ " + o.optInt("beats")
        val vt = o.optInt("vt"); val runs = o.optInt("runs"); val pairs = o.optInt("pairs")
        vC3.text = "ДВОЙКИ $pairs СЕРИИ $runs"; vC3.setTextColor(if (runs > 0) Y else G)
        vC4.text = "КТ $vt · QTC " + (if (o.isNull("qtc")) "-" else o.optInt("qtc").toString())
        vC4.setTextColor(if (vt > 0) RED else G)
        val ront = o.optInt("ront")
        vQt.text = if (o.isNull("qt_margin")) "СЛАБ УДАР СЛЕД QT -" else "СЛАБ УДАР СЛЕД QT " + sgn(o.optInt("qt_margin")) + " MS (МИН " + sgn(o.optInt("qt_margin_min")) + ") · УЯЗВ. ЗОНА " + ront
        vQt.setTextColor(if (ront > 0) RED else G)
        // Интервал на сцепление: от началото на нормалния удар до началото на слабия (медиана за записа и променливост).
        val ci = o.optJSONObject("coupling")
        vCi.text = if (ci == null) "СЦЕПЛЕНИЕ -" else "СЦЕПЛЕНИЕ " + ci.optInt("median") + " MS (" + ci.optInt("p5") + "–" + ci.optInt("p95") + ")" +
            (if (ci.isNull("sd_corr")) "" else " · ПРОМЕНЛ. " + String.format(Locale.US, "%.0f", ci.optDouble("sd_corr"))) + (if (ci.isNull("last")) "" else " · ПОСЛ. " + ci.optInt("last"))

        val ev = o.optJSONArray("events")
        val e0 = if (ev != null && ev.length() > 0) ev.optJSONArray(0) else null
        if (e0 != null) {
            vLast.text = ("ПОСЛЕДНО: " + e0.optString(0) + " " + e0.optString(1)).uppercase(); vLast.setTextColor(colorOf(e0.optString(1)))
        } else vLast.text = ""

        val arr = o.optJSONArray("ecg")
        if (arr != null && arr.length() > 10) {
            val d = IntArray(arr.length()); for (i in 0 until arr.length()) d[i] = arr.optInt(i)
            ecg.set(d)
        }
        val hr = o.optJSONArray("hr"); val hw = o.optJSONArray("hw")
        if (hr != null && hw != null) {
            val a = IntArray(hr.length()); for (i in 0 until hr.length()) a[i] = hr.optInt(i)
            val b = IntArray(hw.length()); for (i in 0 until hw.length()) b[i] = hw.optInt(i)
            pulse.set(a, b, o.optInt("hr_step", 10))
        }
    }

    private fun refreshEvents() {
        val raw = if (src == "o2" && EcgService.o2Enabled) EcgService.o2EventsJson else if (src == "ms" && EcgService.msEnabled) EcgService.msEventsJson else EcgService.eventsJson
        if (raw == shownEvents) return                      // без промяна: не пипаме текста, за да не скача при плъзгане
        shownEvents = raw
        val ev = try { JSONArray(raw) } catch (_: Throwable) { JSONArray() }
        val sb = SpannableStringBuilder()
        if (ev.length() == 0) sb.append("НЯМА СЪБИТИЯ ЗАСЕГА")
        for (i in 0 until ev.length()) {
            val e = ev.optJSONArray(i) ?: continue
            val kind = e.optString(1); val det = e.optString(2)
            val line = (e.optString(0) + "  " + kind + (if (det.isNotEmpty()) "\n          $det" else "")).uppercase() + "\n"
            val s = sb.length; sb.append(line)
            sb.setSpan(ForegroundColorSpan(colorOf(kind)), s, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        vEvents.text = sb
    }

    // ---------- бутони ----------
    private fun toggle() {
        if (EcgService.running) stopService(Intent(this, EcgService::class.java))
        else if (missing().filter { it != Manifest.permission.POST_NOTIFICATIONS }.isEmpty()) startEcg()
        else requestPermissions(missing().toTypedArray(), 1)
    }

    /** Събира файловете на текущия запис в един ZIP (във фон) и го подава за споделяне (Viber, Drive, поща). */
    private fun share() {
        val list = try { JSONArray(EcgService.filesJson) } catch (_: Throwable) { JSONArray() }
        try { val more = JSONArray(EcgService.msFilesJson); for (i in 0 until more.length()) list.put(more.optString(i)) } catch (_: Throwable) { }
        try { val more = JSONArray(EcgService.o2FilesJson); for (i in 0 until more.length()) list.put(more.optString(i)) } catch (_: Throwable) { }
        if (list.length() == 0) { Toast.makeText(this, "Още няма запис.", Toast.LENGTH_SHORT).show(); return }
        Toast.makeText(this, "Подготвям файла ... (при дълъг запис отнема до минута)", Toast.LENGTH_LONG).show()
        val dir = getExternalFilesDir(null) ?: filesDir
        val zip = File(dir, "PolarH10_" + SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date()) + ".zip")
        Thread {
            try {
                for (old in dir.listFiles { f -> f.name.startsWith("PolarH10_") && f.name.endsWith(".zip") } ?: arrayOf()) old.delete()
                ZipOutputStream(FileOutputStream(zip)).use { z ->
                    for (i in 0 until list.length()) {
                        val f = File(list.optString(i)); if (!f.exists()) continue
                        z.putNextEntry(ZipEntry(f.name)); FileInputStream(f).use { it.copyTo(z) }; z.closeEntry()
                    }
                }
                ui.post {
                    try {
                        val uri = FileProvider.getUriForFile(this, "bg.novacom.polarh10.files", zip)
                        val send = Intent(Intent.ACTION_SEND); send.type = "application/zip"
                        send.putExtra(Intent.EXTRA_STREAM, uri); send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        startActivity(Intent.createChooser(send, "Изпрати записа"))
                    } catch (e: Throwable) { Toast.makeText(this, "Не успях да изпратя файла: " + e.message, Toast.LENGTH_LONG).show() }
                }
            } catch (e: Throwable) {
                ui.post { Toast.makeText(this, "Не успях да подготвя файла: " + e.message, Toast.LENGTH_LONG).show() }
            }
        }.start()
    }
}

/** Лента около тревога: кривата, буква над всеки удар и пунктирана черта в момента на тревогата. */
class StripView(context: Context, g: Int, private val dim: Int, private val yel: Int, private val red: Int, font: Typeface, private val d1: Float) : View(context) {
    private var data: IntArray = IntArray(0)
    private var offs: FloatArray = FloatArray(0)
    private var labs: Array<String> = arrayOf()
    private var ev = 0f
    private var hz = 130
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = g; style = Paint.Style.STROKE; strokeWidth = 2f }
    private val mark = Paint().apply { color = dim; style = Paint.Style.STROKE; strokeWidth = 1.5f * d1; pathEffect = DashPathEffect(floatArrayOf(6f * d1, 5f * d1), 0f) }
    private val txt = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = font; textSize = 17f * d1; textAlign = Paint.Align.CENTER }
    private val path = Path()

    init { setLayerType(View.LAYER_TYPE_SOFTWARE, null) }

    fun set(d: IntArray, o: FloatArray, l: Array<String>, e: Float, h: Int) { data = d; offs = o; labs = l; ev = e; hz = if (h > 0) h else 130; invalidate() }

    override fun onDraw(canvas: Canvas) {
        val n = data.size; if (n < 2) return
        val w = width.toFloat(); val h = height.toFloat(); val top = 22f * d1
        // мащаб по 1-99-ия процентил: един голям скок да не смачка цялата лента (той се реже отгоре и отдолу)
        val s = data.sortedArray(); val lo = s[(n * 0.01f).toInt()]; val hi = s[minOf(n - 1, (n * 0.99f).toInt())]
        val span = maxOf(600, hi - lo).toFloat() * 1.25f; val mid = (hi + lo) / 2f
        path.reset()
        for (i in 0 until n) {
            val x = w * i / (n - 1)
            val y = (top + (h - top) / 2f - (data[i] - mid) / span * (h - top)).coerceIn(top, h)
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        canvas.drawPath(path, line)
        val dur = n.toFloat() / hz
        val xe = w * ev / dur; canvas.drawLine(xe, top, xe, h, mark)
        for (i in offs.indices) {
            val l = if (i < labs.size) labs[i] else ""
            txt.color = when (l) { "W" -> red; "X" -> yel; "S" -> yel; else -> dim }
            canvas.drawText(when (l) { "W" -> "С"; "X" -> "?"; "S" -> "Р"; else -> "Н" }, (w * offs[i] / dur).coerceIn(8f * d1, w - 8f * d1), 17f * d1, txt)
        }
    }
}

/** Лента с последните 6 секунди ЕКГ. */
class EcgView(context: Context, color: Int) : View(context) {
    private var data: IntArray = IntArray(0)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { this.color = color; style = Paint.Style.STROKE; strokeWidth = 2.5f }
    private val path = Path()

    fun set(d: IntArray) { data = d; invalidate() }

    override fun onDraw(canvas: Canvas) {
        val n = data.size; if (n < 2) return
        var lo = Int.MAX_VALUE; var hi = Int.MIN_VALUE
        for (v in data) { if (v < lo) lo = v; if (v > hi) hi = v }
        val span = maxOf(400, hi - lo).toFloat(); val mid = (hi + lo) / 2f
        val h = height.toFloat(); val w = width.toFloat(); val pad = h * 0.08f
        path.reset()
        for (i in 0 until n) {
            val x = w * i / (n - 1); val y = h / 2f - (data[i] - mid) / span * (h - 2 * pad)
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        canvas.drawPath(path, paint)
    }
}

/**
 * Пулсът (удара в минута) от началото на записа, по една точка на всеки няколко секунди; натрупва се.
 * Жълтите чертички долу показват интервалите, в които е имало слаби удари.
 */
class PulseView(context: Context, g: Int, dim: Int, yel: Int, font: Typeface, private val d1: Float) : View(context) {
    private var hr: IntArray = IntArray(0)
    private var hw: IntArray = IntArray(0)
    private var step = 10
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = g; style = Paint.Style.STROKE; strokeWidth = d1 * 1.5f }
    private val grid = Paint().apply { color = dim; style = Paint.Style.STROKE; strokeWidth = d1; pathEffect = DashPathEffect(floatArrayOf(d1 * 3, d1 * 4), 0f) }
    private val mark = Paint().apply { color = yel; style = Paint.Style.STROKE; strokeWidth = d1 * 1.5f }
    private val txt = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = dim; typeface = font; textSize = d1 * 15f }
    private val path = Path()

    init { setLayerType(LAYER_TYPE_SOFTWARE, null) }

    fun set(a: IntArray, b: IntArray, s: Int) { hr = a; hw = b; step = if (s > 0) s else 10; invalidate() }

    override fun onDraw(c: Canvas) {
        val w = width.toFloat(); val h = height.toFloat()
        val left = d1 * 30f; val bottom = h - d1 * 18f; val top = d1 * 4f
        var lo = 50; var hi = 110
        for (v in hr) if (v > 0) { if (v - 5 < lo) lo = v - 5; if (v + 5 > hi) hi = v + 5 }
        val range = (hi - lo).toFloat()
        var gv = ((lo + 19) / 20) * 20
        while (gv <= hi) {
            val yy = bottom - (gv - lo) / range * (bottom - top)
            c.drawLine(left, yy, w, yy, grid); c.drawText(gv.toString(), 0f, yy + d1 * 5f, txt); gv += 20
        }
        val n = hr.size
        val total = maxOf(n, 30)                                   // първите 5 минути оста е фиксирана, после се свива
        val dx = (w - left) / total.toFloat()
        path.reset(); var pen = false
        for (i in 0 until n) {
            val v = hr[i]
            if (v <= 0) { pen = false; continue }
            val x = left + dx * (i + 0.5f); val yy = bottom - (v - lo) / range * (bottom - top)
            if (!pen) { path.moveTo(x, yy); pen = true } else path.lineTo(x, yy)
            if (i < hw.size && hw[i] > 0) c.drawLine(x, bottom + d1 * 2f, x, bottom + d1 * 7f, mark)
        }
        c.drawPath(path, line)
        val sec = total * step
        val label = if (sec >= 3600) String.format(Locale.US, "%d:%02d Ч", sec / 3600, sec % 3600 / 60) else String.format(Locale.US, "%d МИН", sec / 60)
        c.drawText("0", left, h - d1 * 2f, txt)
        c.drawText(label, w - txt.measureText(label), h - d1 * 2f, txt)
    }
}

/** Кислородът във времето: ос 80-100%, прекъсната черта на 90%; под 90% точките са жълти. */
class O2View(context: Context, g: Int, dim: Int, yel: Int, font: Typeface, private val d1: Float) : View(context) {
    private var v: IntArray = IntArray(0)
    private var step = 10
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = g; style = Paint.Style.STROKE; strokeWidth = d1 * 1.5f }
    private val grid = Paint().apply { color = dim; style = Paint.Style.STROKE; strokeWidth = d1; pathEffect = DashPathEffect(floatArrayOf(d1 * 3, d1 * 4), 0f) }
    private val low = Paint().apply { color = yel; style = Paint.Style.STROKE; strokeWidth = d1 * 1.5f; pathEffect = DashPathEffect(floatArrayOf(d1 * 6, d1 * 4), 0f) }
    private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = yel; style = Paint.Style.FILL }
    private val txt = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = dim; typeface = font; textSize = d1 * 15f }
    private val path = Path()

    init { setLayerType(LAYER_TYPE_SOFTWARE, null) }

    private var pv: IntArray = IntArray(0)

    /** a = най-ниският кислород за всяка стъпка, p = средният пулс за същата стъпка (0 = няма стойност). */
    fun set(a: IntArray, s: Int, p: IntArray = IntArray(0)) { v = a; pv = p; step = if (s > 0) s else 10; invalidate() }

    override fun onDraw(c: Canvas) {
        val w = width.toFloat(); val h = height.toFloat()
        val left = d1 * 30f; val axis = h - d1 * 18f; val top = d1 * 4f
        val two = pv.isNotEmpty()
        // две ленти една под друга с обща ос на времето: кислород горе, пулс долу (не две скали върху една лента)
        val bottom = if (two) top + (axis - top) * 0.58f else axis
        val total = maxOf(v.size, 30)
        val dx = (w - left) / total.toFloat()
        var lo = 85; val hi = 100
        for (x in v) if (x in 50..84 && x - 2 < lo) lo = x - 2
        val range = (hi - lo).toFloat()
        var gv = ((lo + 4) / 5) * 5
        while (gv <= hi) {
            val yy = bottom - (gv - lo) / range * (bottom - top)
            c.drawLine(left, yy, w, yy, if (gv == 90) low else grid); c.drawText(gv.toString(), 0f, yy + d1 * 5f, txt); gv += 5
        }
        path.reset(); var pen = false
        for (i in 0 until v.size) {
            val x0 = v[i]
            if (x0 <= 0) { pen = false; continue }
            val x = left + dx * (i + 0.5f); val yy = bottom - (x0 - lo) / range * (bottom - top)
            if (!pen) { path.moveTo(x, yy); pen = true } else path.lineTo(x, yy)
            if (x0 < 90) c.drawCircle(x, yy, d1 * 2f, dot)
        }
        c.drawPath(path, line)
        if (two) {
            c.drawText("O2 %", w - txt.measureText("O2 %"), top + d1 * 13f, txt)
            val pTop = bottom + d1 * 14f
            var plo = 40; var phi = 100
            for (x in pv) if (x > 0) { if (x - 3 < plo) plo = x - 3; if (x + 3 > phi) phi = x + 3 }
            plo = plo / 10 * 10; phi = (phi + 9) / 10 * 10
            val pr = (phi - plo).toFloat()
            val stepG = if (pr > 80) 40 else 20
            var g2 = plo
            while (g2 <= phi) {
                val yy = axis - (g2 - plo) / pr * (axis - pTop)
                c.drawLine(left, yy, w, yy, grid); c.drawText(g2.toString(), 0f, yy + d1 * 5f, txt); g2 += stepG
            }
            val y48 = axis - (48 - plo) / pr * (axis - pTop)                 // под 48: ориентир за слабите удари
            if (48 > plo) c.drawLine(left, y48, w, y48, low)
            path.reset(); pen = false
            for (i in 0 until minOf(pv.size, total)) {
                val x0 = pv[i]
                if (x0 <= 0) { pen = false; continue }
                val x = left + dx * (i + 0.5f); val yy = axis - (x0 - plo) / pr * (axis - pTop)
                if (!pen) { path.moveTo(x, yy); pen = true } else path.lineTo(x, yy)
            }
            c.drawPath(path, line)
            c.drawText("ПУЛС", w - txt.measureText("ПУЛС"), pTop + d1 * 13f, txt)
        }
        val sec = total * step
        val label = if (sec >= 3600) String.format(Locale.US, "%d:%02d Ч", sec / 3600, sec % 3600 / 60) else String.format(Locale.US, "%d МИН", sec / 60)
        c.drawText("0", left, h - d1 * 2f, txt)
        c.drawText(label, w - txt.measureText(label), h - d1 * 2f, txt)
    }
}
