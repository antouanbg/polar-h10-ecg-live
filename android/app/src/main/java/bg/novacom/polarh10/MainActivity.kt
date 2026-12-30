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
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.net.Uri
import android.provider.Settings
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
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

    private lateinit var font: Typeface
    private val ui = Handler(Looper.getMainLooper())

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
    private lateinit var vEvents: TextView
    private lateinit var vStop: TextView
    private lateinit var ecg: EcgView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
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

    /** За запис цяла нощ: телефонът не бива да приспива приложението. Пита се веднъж на пускане. */
    private fun askBattery() {
        try {
            val pm = getSystemService(PowerManager::class.java)
            if (!pm.isIgnoringBatteryOptimizations(packageName)) {
                val i = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName"))
                startActivity(i)
            }
        } catch (_: Throwable) { }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        buildUi()
        refresh()
    }

    override fun onResume() { super.onResume(); ui.post(loop) }
    override fun onPause() { super.onPause(); ui.removeCallbacks(loop) }

    private val loop = object : Runnable {
        override fun run() { refresh(); ui.postDelayed(this, 500) }
    }

    // ---------- изграждане на екрана ----------
    private fun dp(v: Float): Int = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics).toInt()

    private fun tv(text: String, sp: Float, color: Int): TextView {
        val t = TextView(this)
        t.text = text; t.setTextColor(color); t.typeface = font
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp); t.letterSpacing = 0.05f; t.includeFontPadding = false
        return t
    }

    private fun sep(): View {
        val v = object : View(this) {
            val p = Paint().apply { color = DIM; style = Paint.Style.STROKE; strokeWidth = dp(1f).toFloat(); pathEffect = DashPathEffect(floatArrayOf(dp(4f).toFloat(), dp(3f).toFloat()), 0f) }
            override fun onDraw(c: Canvas) { c.drawLine(0f, height / 2f, width.toFloat(), height / 2f, p) }
        }
        v.setLayerType(View.LAYER_TYPE_SOFTWARE, null)
        v.layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(11f))
        return v
    }

    private fun row(parent: LinearLayout, label: String, sp: Float = 19f): TextView {
        val r = LinearLayout(this); r.orientation = LinearLayout.HORIZONTAL; r.gravity = Gravity.BOTTOM
        val l = tv(label, 19f, DIM); l.layoutParams = LinearLayout.LayoutParams(dp(74f), LinearLayout.LayoutParams.WRAP_CONTENT)
        val v = tv("-", sp, G); v.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        r.addView(l); r.addView(v); parent.addView(r)
        return v
    }

    private fun pair(parent: LinearLayout): Pair<TextView, TextView> {
        val r = LinearLayout(this); r.orientation = LinearLayout.HORIZONTAL
        val a = tv("", 19f, G); a.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        val b = tv("", 19f, G); b.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        r.addView(a); r.addView(b); parent.addView(r)
        return Pair(a, b)
    }

    private fun button(text: String, onClick: () -> Unit): TextView {
        val b = tv(text, 21f, G); b.gravity = Gravity.CENTER
        val bgd = GradientDrawable(); bgd.setColor(BG); bgd.setStroke(dp(1f), G); b.background = bgd
        val lp = LinearLayout.LayoutParams(0, dp(48f), 1f); lp.marginEnd = dp(6f); lp.topMargin = dp(6f); b.layoutParams = lp; b.maxLines = 1
        b.isClickable = true; b.setOnClickListener { onClick() }
        return b
    }

    private fun column(): LinearLayout {
        val c = LinearLayout(this); c.orientation = LinearLayout.VERTICAL
        return c
    }

    private fun buildUi() {
        val cfg = resources.configuration
        // две колони: легнал телефон, таблет или разгънат сгъваем телефон (широк екран)
        val land = cfg.orientation == Configuration.ORIENTATION_LANDSCAPE || cfg.screenWidthDp >= 600
        val big = cfg.screenWidthDp >= 600 && cfg.screenHeightDp >= 600
        val root = column(); root.setBackgroundColor(BG); root.setPadding(dp(16f), dp(14f), dp(16f), dp(10f))

        val head = LinearLayout(this); head.orientation = LinearLayout.HORIZONTAL
        val title = tv("POLAR H10 ЕКГ", 19f, G); title.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        vTime = tv("", 19f, G)
        head.addView(title); head.addView(vTime); root.addView(head)
        vVer = tv("", 17f, DIM); root.addView(vVer)
        root.addView(sep())

        val left = column(); val right = column()

        vConn = row(left, "ВРЪЗКА"); vStrap = row(left, "КОЛАН"); vPose = row(left, "ПОЗА")
        vConn.maxLines = 3; vStrap.maxLines = 2
        left.addView(sep())
        vPulse = row(left, "ПУЛС", 38f); vRhythm = row(left, "РИТЪМ")
        left.addView(sep())
        val br = LinearLayout(this); br.orientation = LinearLayout.HORIZONTAL; br.gravity = Gravity.BOTTOM
        val bl = tv("ТОВАР", 19f, DIM); bl.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        vBurden = tv("- %", 64f, G); vBurden.gravity = Gravity.END
        br.addView(bl); br.addView(vBurden); left.addView(br)
        vSub = tv("", 17f, G); left.addView(vSub)
        left.addView(sep())
        val p1 = pair(left); vC1 = p1.first; vC2 = p1.second
        val p2 = pair(left); vC3 = p2.first; vC4 = p2.second

        ecg = EcgView(this, G); ecg.layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(if (big) 180f else if (land) 84f else 76f))
        if (!land) right.addView(sep())
        right.addView(ecg)
        right.addView(sep())
        right.addView(tv("СЪБИТИЯ", 19f, DIM))
        vEvents = tv("", 17f, G); vEvents.minLines = 3
        vEvents.layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f)
        right.addView(vEvents)

        val btns = LinearLayout(this); btns.orientation = LinearLayout.HORIZONTAL
        vStop = button("[ СТОП ]") { toggle() }
        btns.addView(vStop)
        btns.addView(button("[ ЗАПИСИ ]") { share() })
        btns.addView(button("[ НАСТР. ]") { Toast.makeText(this, "Настройките за тревоги идват в следващата версия. Въпроси: support@novacom.bg", Toast.LENGTH_LONG).show() })
        right.addView(btns)
        val foot = tv("ПОРЪЧКИ И ВЪПРОСИ: support@novacom.bg", 15f, DIM); foot.gravity = Gravity.CENTER; foot.setPadding(0, dp(6f), 0, 0)
        right.addView(foot)

        if (land) {
            val body = LinearLayout(this); body.orientation = LinearLayout.HORIZONTAL
            left.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f).also { it.marginEnd = dp(18f) }
            right.layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1f)
            body.addView(left); body.addView(right)
            body.layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f)
            root.addView(body)
        } else {
            left.layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
            right.layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f)
            root.addView(left); root.addView(right)
        }
        // ако съдържанието не се побира (малък екран, дълъг надпис) - целият екран се плъзга, вместо да се реже
        val outer = ScrollView(this); outer.isFillViewport = true; outer.setBackgroundColor(BG)
        outer.addView(root, android.widget.FrameLayout.LayoutParams(android.widget.FrameLayout.LayoutParams.MATCH_PARENT, android.widget.FrameLayout.LayoutParams.WRAP_CONTENT))
        setContentView(outer)
    }

    // ---------- показване ----------
    private fun pc(o: JSONObject, k: String): String = if (o.isNull(k)) "-" else String.format(Locale("bg"), "%.1f", o.optDouble(k)).replace('.', ',') + "%"

    private fun refresh() {
        vTime.text = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        vStop.text = if (EcgService.running) "[ СТОП ]" else "[ СТАРТ ]"
        val o = try { JSONObject(EcgService.stateJson) } catch (_: Throwable) { JSONObject() }
        val bat = if (EcgService.battery >= 0) " · БАТ. " + EcgService.battery + "%" else ""
        vConn.text = (EcgService.conn + bat).uppercase()
        vConn.setTextColor(if (EcgService.conn.startsWith("свързан")) G else Y)
        if (!o.optBoolean("ready", false)) {
            vVer.text = "ВЕРСИЯ 0.1.2 · " + (if (EcgService.running) "ПОДГОТОВКА ..." else "СПРЯНО")
            return
        }
        val el = o.optInt("elapsed"); val err = o.optString("err", "")
        vVer.text = String.format(Locale.US, "ВЕРСИЯ %s · ЗАПИС %02d:%02d:%02d · %.1f MB%s", o.optString("version"), el / 3600, el % 3600 / 60, el % 60, o.optLong("bytes") / 1048576.0, if (o.optBoolean("model")) "" else " · БЕЗ МОДЕЛ")
        if (err.isNotEmpty()) { vVer.text = "ГРЕШКА В СМЕТКИТЕ: $err"; vVer.setTextColor(RED) } else vVer.setTextColor(DIM)
        val lvl = o.optInt("strap_level")
        vStrap.text = o.optString("strap").uppercase(); vStrap.setTextColor(if (lvl == 0) G else if (lvl == 1) Y else RED)
        val pose = o.optString("pose")
        vPose.text = if (pose.isEmpty()) "-" else pose.uppercase()
        val bad = o.optBoolean("bad_signal")
        if (bad) { vPulse.text = "-"; vPulse.setTextSize(TypedValue.COMPLEX_UNIT_SP, 38f); vPulse.setTextColor(Y) }
        else if (o.optBoolean("irregular")) { vPulse.text = "● НЕРАВНОМЕРЕН ИМПУЛС"; vPulse.setTextSize(TypedValue.COMPLEX_UNIT_SP, 19f); vPulse.setTextColor(RED) }
        else {
            vPulse.text = if (o.isNull("pulse")) "-" else o.optInt("pulse").toString() + " /МИН"
            vPulse.setTextSize(TypedValue.COMPLEX_UNIT_SP, 38f)
            val p = o.optInt("pulse", 60); vPulse.setTextColor(if (p in 50..100) G else Y)
        }
        val rh = o.optString("rhythm")
        vRhythm.text = rh.uppercase()
        vRhythm.setTextColor(if (rh == "спокоен") G else if (rh.contains("мъждене") || rh == "лош сигнал") RED else Y)
        val b5 = if (o.isNull("burden5")) 0.0 else o.optDouble("burden5")
        vBurden.text = String.format(Locale("bg"), "%.1f", o.optDouble("burden", 0.0)).replace('.', ',') + " %"
        vBurden.setTextColor(if (o.optDouble("burden", 0.0) >= 10.0 || b5 >= 20.0) Y else G)
        vSub.text = "5 МИН " + pc(o, "burden5") + "    1 Ч " + pc(o, "burden60") + "    БИГЕМ. " + pc(o, "bigeminy")
        vC1.text = "СЛАБИ УДАРИ " + o.optInt("weak"); vC2.text = "ВСИЧКИ " + o.optInt("beats")
        val vt = o.optInt("vt"); val runs = o.optInt("runs"); val pairs = o.optInt("pairs")
        vC3.text = "ДВОЙКИ $pairs СЕРИИ $runs"; vC3.setTextColor(if (runs > 0) Y else G)
        vC4.text = "КТ $vt · QTC " + (if (o.isNull("qtc")) "-" else o.optInt("qtc").toString())
        vC4.setTextColor(if (vt > 0) RED else G)

        val ev = o.optJSONArray("events") ?: JSONArray()
        val sb = SpannableStringBuilder()
        val red = listOf("камерна тахикардия", "продължителна камерна тахикардия", "пауза", "дълъг QTc", "неравен ритъм", "предсърдно мъждене", "камерно мъждене", "лош сигнал")
        val calm = listOf("начало на записа", "връзка с колана", "сигналът се върна", "поправка")
        for (i in 0 until ev.length()) {
            val e = ev.optJSONArray(i) ?: continue
            val kind = e.optString(1); val det = e.optString(2)
            val line = (e.optString(0) + " " + kind + (if (det.isNotEmpty()) " – $det" else "")).uppercase() + "\n"
            val s = sb.length; sb.append(line)
            sb.setSpan(ForegroundColorSpan(if (kind in red) RED else if (kind in calm) G else Y), s, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        vEvents.text = sb

        val arr = o.optJSONArray("ecg")
        if (arr != null && arr.length() > 10) {
            val d = IntArray(arr.length()); for (i in 0 until arr.length()) d[i] = arr.optInt(i)
            ecg.set(d)
        }
    }

    // ---------- бутони ----------
    private fun toggle() {
        if (EcgService.running) stopService(Intent(this, EcgService::class.java))
        else if (missing().filter { it != Manifest.permission.POST_NOTIFICATIONS }.isEmpty()) startEcg()
        else requestPermissions(missing().toTypedArray(), 1)
    }

    /** Събира файловете на текущия запис в един ZIP и го подава за споделяне (Viber, Drive, поща). */
    private fun share() {
        val list = try { JSONArray(EcgService.filesJson) } catch (_: Throwable) { JSONArray() }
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
