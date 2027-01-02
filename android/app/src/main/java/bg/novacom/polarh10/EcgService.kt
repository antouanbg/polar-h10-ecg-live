package bg.novacom.polarh10

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.annotation.SuppressLint
import android.app.Service
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.polar.sdk.api.PolarBleApi
import com.polar.sdk.api.PolarBleApiCallback
import com.polar.sdk.api.PolarBleApiDefaultImpl
import com.polar.sdk.api.model.PolarAccelerometerData
import com.polar.sdk.api.model.PolarDeviceInfo
import com.polar.sdk.api.model.PolarEcgData
import com.polar.sdk.api.model.PolarSensorSetting
import io.reactivex.rxjava3.disposables.Disposable

/**
 * Работи и при заключен екран: държи връзката с колана, подава пробите на сметките (Python, същите като на
 * компютъра) и пази последното състояние за екрана.
 */
class EcgService : Service() {

    companion object {
        @Volatile var stateJson: String = "{\"ready\":false}"
        @Volatile var conn: String = "няма връзка"
        @Volatile var battery: Int = -1
        @Volatile var batteryAt: String = ""                 // час на последното отчитане на батерията
        @Volatile var running: Boolean = false
        @Volatile var filesJson: String = "[]"
        @Volatile var eventsJson: String = "[]"
        @Volatile var stripsJson: String = "[]"          // лентите около тревогите (обновява се само при нова лента)
        // втори сензор (Movesense MD) - включва се от страницата "Сензори"; изключен по подразбиране
        @Volatile var msEnabled: Boolean = false
        @Volatile var msStateJson: String = "{\"ready\":false}"
        @Volatile var msConn: String = "изключен"
        @Volatile var msBattery: Int = -1
        @Volatile var msBatteryAt: String = ""
        @Volatile var msFilesJson: String = "[]"
        @Volatile var msEventsJson: String = "[]"
        // трети сензор (пръстен за кислород O2Ring) - включва се от страницата "Сензори"; изключен по подразбиране
        @Volatile var o2Enabled: Boolean = false
        @Volatile var o2StateJson: String = "{\"ready\":false}"
        @Volatile var o2Conn: String = "изключен"
        @Volatile var o2FilesJson: String = "[]"
        @Volatile var o2EventsJson: String = "[]"
        const val ACTION_O2_ON = "bg.novacom.polarh10.O2_ON"
        const val ACTION_MARK = "bg.novacom.polarh10.MARK"
        const val ACTION_CLOCK = "bg.novacom.polarh10.CLOCK"
        const val MARK = "отбелязано от мен"
        const val ACTION_O2_OFF = "bg.novacom.polarh10.O2_OFF"
        const val ACTION_MS_ON = "bg.novacom.polarh10.MS_ON"
        const val ACTION_MS_OFF = "bg.novacom.polarh10.MS_OFF"
        private const val CHANNEL = "ecg"
    }

    private var api: PolarBleApi? = null
    private var ecgD: Disposable? = null
    private var accD: Disposable? = null
    private var ecgAt = 0L            // кога за последно дойдоха ЕКГ проби (ms)
    private var batLogAt = 0L
    private var accAt = 0L            // кога за последно дойдоха данни от акселерометъра (ms)
    private var accWarned = false     // вече е записано събитие, че акселерометърът липсва
    private var accWatching = false
    private var autoD: Disposable? = null
    private lateinit var thread: HandlerThread
    private lateinit var h: Handler
    private var bridge: PyObject? = null
    private var wake: PowerManager.WakeLock? = null
    private var stopped = false
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var liveId: String? = null
    @Volatile private var gotEcg = false
    @Volatile private var addr: String? = null
    private var batGatt: BluetoothGatt? = null
    private var bridgeMs: PyObject? = null
    private var ms: MovesenseClient? = null
    private var bridgeO2: PyObject? = null
    private var o2: O2RingClient? = null
    private var outDir: String = ""
    private val BAS = java.util.UUID.fromString("0000180f-0000-1000-8000-00805f9b34fb")
    private val LVL = java.util.UUID.fromString("00002a19-0000-1000-8000-00805f9b34fb")

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        running = true
        conn = "търся колана ..."
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "ЕКГ на живо", NotificationManager.IMPORTANCE_LOW))
        val n: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setContentTitle("Rithmo")
            .setContentText("следи и записва")
            .setSmallIcon(android.R.drawable.ic_menu_compass)
            .setOngoing(true)
            .build()
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE else 0
        ServiceCompat.startForeground(this, 1, n, type)

        val pm = getSystemService(PowerManager::class.java)
        wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "polarh10:ecg").also { it.acquire() }

        if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
        thread = HandlerThread("ecg-py").also { it.start() }
        h = Handler(thread.looper)
        val out = (getExternalFilesDir(null) ?: filesDir).absolutePath
        outDir = out
        h.post {
            try {
                val b = Python.getInstance().getModule("bridge")
                filesJson = b.callAttr("start", out, true).toString()
                stripsSeen = -1; stripsJson = "[]"
                bridge = b
            } catch (e: Throwable) {
                conn = "грешка в сметките: " + (e.message ?: e.toString())
            }
            tick()
        }
        setupPolar()
        main.postDelayed({ readBattery() }, 2 * 60 * 1000L)
        if (getSharedPreferences("cfg", 0).getBoolean("movesense", false)) startMs()
        if (getSharedPreferences("cfg", 0).getBoolean("o2ring", false)) startO2()
    }

    /** Вторият сензор: собствено копие на сметките и собствени файлове; Polar H10 не се пипа. */
    private fun startMs() {
        if (ms != null || stopped) return
        msEnabled = true; msConn = "търся сензора ..."
        h.post {
            try {
                val b = Python.getInstance().getModule("bridge_ms")
                msFilesJson = b.callAttr("start", outDir, true).toString()
                bridgeMs = b
            } catch (e: Throwable) {
                msConn = "грешка в сметките: " + (e.message ?: e.toString())
            }
        }
        ms = MovesenseClient(applicationContext, h) { bridgeMs }.also { it.start() }
    }

    private fun stopMs() {
        msEnabled = false
        try { ms?.stop() } catch (_: Throwable) { }
        ms = null
        h.post {
            try { bridgeMs?.callAttr("stop") } catch (_: Throwable) { }
            bridgeMs = null
            msStateJson = "{\"ready\":false}"; msConn = "изключен"; msBattery = -1
        }
    }

    /** Третият сензор: пръстен за кислород. Собствени сметки и файлове; ЕКГ сензорите не се пипат. */
    private fun startO2() {
        if (o2 != null || stopped) return
        o2Enabled = true; o2Conn = "търся пръстена ..."
        h.post {
            try {
                val b = Python.getInstance().getModule("bridge_o2")
                o2FilesJson = b.callAttr("start", outDir, true).toString()
                bridgeO2 = b
            } catch (e: Throwable) {
                o2Conn = "грешка в сметките: " + (e.message ?: e.toString())
            }
        }
        o2 = O2RingClient(applicationContext, h) { bridgeO2 }.also { it.start() }
    }

    private fun stopO2() {
        o2Enabled = false
        try { o2?.stop() } catch (_: Throwable) { }
        o2 = null
        h.post {
            try { bridgeO2?.callAttr("stop") } catch (_: Throwable) { }
            bridgeO2 = null
            o2StateJson = "{\"ready\":false}"; o2Conn = "изключен"
        }
    }

    private var stripsSeen = -1

    private fun tick() {
        if (stopped) return
        try {
            val b = bridge
            if (b != null) {
                stateJson = b.callAttr("state").toString()
                filesJson = b.callAttr("files").toString()
                eventsJson = b.callAttr("events_all").toString()
                val sn = b.callAttr("strips_n").toInt()
                if (sn != stripsSeen) { stripsSeen = sn; stripsJson = b.callAttr("strips").toString() }
            }
            val m = bridgeMs; val c = ms
            if (m != null) {
                msStateJson = m.callAttr("state").toString()
                msFilesJson = m.callAttr("files").toString()
                msEventsJson = m.callAttr("events_all").toString()
            }
            if (c != null) { if (m != null || !msConn.startsWith("грешка")) msConn = c.conn; msBattery = c.battery; msBatteryAt = c.batteryAt }
            val q = bridgeO2; val qc = o2
            if (q != null) {
                o2StateJson = q.callAttr("state").toString()
                o2FilesJson = q.callAttr("files").toString()
                o2EventsJson = q.callAttr("events_all").toString()
            }
            if (qc != null && (q != null || !o2Conn.startsWith("грешка"))) o2Conn = qc.conn
        } catch (e: Throwable) {
            conn = "грешка: " + (e.message ?: e.toString())
        }
        h.postDelayed({ tick() }, 1000)
    }

    private fun py(name: String, vararg args: Any?) {
        h.post {
            try {
                bridge?.callAttr(name, *args)
            } catch (e: Throwable) {
                conn = "грешка: " + (e.message ?: e.toString())
            }
        }
    }

    private fun setupPolar() {
        val a = PolarBleApiDefaultImpl.defaultImplementation(
            applicationContext,
            setOf(
                PolarBleApi.PolarBleSdkFeature.FEATURE_POLAR_ONLINE_STREAMING,
                PolarBleApi.PolarBleSdkFeature.FEATURE_BATTERY_INFO,
                PolarBleApi.PolarBleSdkFeature.FEATURE_DEVICE_INFO
            )
        )
        api = a
        a.setApiCallback(object : PolarBleApiCallback() {
            override fun blePowerStateChanged(powered: Boolean) {
                if (!powered) conn = "Bluetooth е изключен"
            }

            override fun deviceConnecting(polarDeviceInfo: PolarDeviceInfo) {
                conn = "свързвам се ..."
            }

            override fun deviceConnected(polarDeviceInfo: PolarDeviceInfo) {
                conn = "свързан " + polarDeviceInfo.deviceId
                addr = polarDeviceInfo.address
                py("note", "връзка с колана", polarDeviceInfo.deviceId)
            }

            override fun deviceDisconnected(polarDeviceInfo: PolarDeviceInfo) {
                conn = "прекъсната - чакам колана"
                liveId = null; gotEcg = false
                ecgD?.dispose(); ecgD = null
                accD?.dispose(); accD = null
                py("gap")
                py("note", "прекъсване", "загубена връзка с колана")
            }

            override fun bleSdkFeatureReady(identifier: String, feature: PolarBleApi.PolarBleSdkFeature) {
                if (feature == PolarBleApi.PolarBleSdkFeature.FEATURE_POLAR_ONLINE_STREAMING) {
                    liveId = identifier; accAt = 0L; ecgAt = 0L; startStreams(identifier)
                    if (!accWatching) { accWatching = true; main.postDelayed({ accWatch() }, 30000) }
                }
            }

            override fun batteryLevelReceived(identifier: String, level: Int) {
                setBattery(level)
            }
        })
        autoD = a.autoConnectToDevice(-80, "180D", null).subscribe({}, { e: Throwable -> conn = "не намирам колана: " + (e.message ?: "") })
    }

    private fun startStreams(id: String) {
        val a = api ?: return
        if (ecgD == null || ecgD!!.isDisposed) {
            ecgD = a.requestStreamSettings(id, PolarBleApi.PolarDeviceDataType.ECG)
                .toFlowable()
                .flatMap { s: PolarSensorSetting -> a.startEcgStreaming(id, s.maxSettings()) }
                .subscribe(
                    { d: PolarEcgData ->
                        if (!gotEcg) { gotEcg = true; conn = "свързан " + id }
                        ecgAt = System.currentTimeMillis()
                        val n = d.samples.size
                        val arr = IntArray(n)
                        for (i in 0 until n) arr[i] = d.samples[i].voltage
                        val t = System.currentTimeMillis() / 1000.0
                        py("feed", arr, t)
                    },
                    { e: Throwable ->
                        val m = e.message ?: ""
                        conn = if (m.contains("ALREADY_IN_STATE")) "коланът е зает: друго устройство или приложение взима ЕКГ (компютър, Polar Flow) - спри го там"
                               else "ЕКГ потокът спря - опитвам пак"
                        ecgD = null; gotEcg = false
                        retryLater()
                    },
                    { }
                )
        }
        if (accD == null || accD!!.isDisposed) {
            accD = a.requestStreamSettings(id, PolarBleApi.PolarDeviceDataType.ACC)
                .toFlowable()
                .flatMap { s: PolarSensorSetting -> a.startAccStreaming(id, s.maxSettings()) }
                .subscribe(
                    { d: PolarAccelerometerData ->
                        accAt = System.currentTimeMillis()
                        accWarned = false
                        val n = d.samples.size
                        val xs = IntArray(n); val ys = IntArray(n); val zs = IntArray(n)
                        for (i in 0 until n) { xs[i] = d.samples[i].x; ys[i] = d.samples[i].y; zs[i] = d.samples[i].z }
                        val t = System.currentTimeMillis() / 1000.0
                        py("feed_acc", xs, ys, zs, t)
                    },
                    { e: Throwable ->
                        // Преди: грешката се гълташе и акселерометърът оставаше спрян до края на записа (нощта 01/02.01.2027).
                        accD = null
                        if (!accWarned) { accWarned = true; py("note", "грешка акселерометър", "потокът от акселерометъра на колана не тръгна (" + (e.message ?: "без описание") + ") - опитвам пак на 30 сек") }
                        main.postDelayed({ val i = liveId; if (!stopped && i != null) startStreams(i) }, 30000)
                    },
                    { }
                )
        }
    }

    /**
     * Пазач на потоците от колана, на всеки 30 сек. Събитията "няма ЕКГ поток" / "няма акселерометър" и надписът на
     * екрана идват от сметките (bridge._streams); тук само се пуска наново потокът, който мълчи.
     */
    private fun accWatch() {
        if (stopped) { accWatching = false; return }
        main.postDelayed({ accWatch() }, 30000)
        val id = liveId ?: return                          // няма връзка: свързването си има собствен повторен опит
        val now = System.currentTimeMillis()
        if (ecgAt == 0L) ecgAt = now
        if (accAt == 0L) accAt = now
        if (now - ecgAt > 20000) {                         // свързан, а ЕКГ не идва
            try { ecgD?.dispose() } catch (_: Throwable) { }
            ecgD = null; gotEcg = false; ecgAt = now; startStreams(id); return
        }
        if (now - accAt > 60000) {                         // ЕКГ идва, акселерометърът мълчи
            try { accD?.dispose() } catch (_: Throwable) { }
            accD = null; accAt = now; startStreams(id)
        }
    }

    private fun setBattery(level: Int) {
        if (level < 0 || level > 100) return
        // В записа остава ред при всяка промяна и поне веднъж на час - за да се вижда дали числото наистина се чете.
        val nowMs = System.currentTimeMillis()
        if (level != battery || nowMs - batLogAt > 3600_000L) { batLogAt = nowMs; py("note", "батерия", "$level% (прочетено от колана)") }
        battery = level
        batteryAt = java.text.SimpleDateFormat("HH:mm", java.util.Locale.US).format(java.util.Date())
    }

    /**
     * Коланът праща нивото на батерията само при свързване. Затова на всеки 10 минути го питам наново:
     * кратко четене на стандартната характеристика за батерия (0x2A19) през същата връзка. ЕКГ потокът не се пипа;
     * при каквато и да е грешка четенето просто се пропуска.
     */
    @SuppressLint("MissingPermission")
    private fun readBattery() {
        if (stopped) return
        main.postDelayed({ readBattery() }, 10 * 60 * 1000L)
        val a = addr ?: return
        if (liveId == null) return
        try {
            try { batGatt?.close() } catch (_: Throwable) { }
            val dev = getSystemService(BluetoothManager::class.java).adapter.getRemoteDevice(a)
            batGatt = dev.connectGatt(this, false, object : BluetoothGattCallback() {
                override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
                    try {
                        if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) g.discoverServices() else g.close()
                    } catch (_: Throwable) { }
                }

                override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
                    try {
                        val c = g.getService(BAS)?.getCharacteristic(LVL)
                        if (c == null || !g.readCharacteristic(c)) g.close()
                    } catch (_: Throwable) { }
                }

                @Deprecated("стария вид, за Android под 13")
                override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
                    try {
                        @Suppress("DEPRECATION") val v = c.value
                        if (status == BluetoothGatt.GATT_SUCCESS && v != null && v.isNotEmpty()) setBattery(v[0].toInt() and 0xFF)
                        g.close()
                    } catch (_: Throwable) { }
                }

                override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray, status: Int) {
                    try {
                        if (status == BluetoothGatt.GATT_SUCCESS && value.isNotEmpty()) setBattery(value[0].toInt() and 0xFF)
                        g.close()
                    } catch (_: Throwable) { }
                }
            }, BluetoothDevice.TRANSPORT_LE)
        } catch (_: Throwable) { }
    }

    /** Потокът не тръгна (например коланът още предава на друго устройство): нов опит след няколко секунди. */
    private fun retryLater() {
        main.postDelayed({
            val id = liveId
            if (!stopped && id != null) startStreams(id)
        }, 5000)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_MS_ON -> startMs()
            ACTION_MS_OFF -> stopMs()
            ACTION_O2_ON -> startO2()
            ACTION_O2_OFF -> stopO2()
            ACTION_CLOCK -> { val d = intent?.getIntExtra("diff", 0) ?: 0; h.post { try { bridge?.callAttr("note", "часовникът на телефона се разминава", (if (d >= 0) "+" else "") + d + " сек спрямо интернет") } catch (_: Throwable) { } } }
            ACTION_MARK -> h.post { for (b in listOf(bridge, bridgeMs, bridgeO2)) try { b?.callAttr("note", MARK, "") } catch (_: Throwable) { } }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        stopped = true
        running = false
        conn = "спрян"
        try { ecgD?.dispose(); accD?.dispose(); autoD?.dispose() } catch (_: Throwable) { }
        try { batGatt?.close() } catch (_: Throwable) { }
        try { ms?.stop() } catch (_: Throwable) { }
        msEnabled = false; msConn = "спрян"
        try { o2?.stop() } catch (_: Throwable) { }
        o2Enabled = false; o2Conn = "спрян"
        try { api?.shutDown() } catch (_: Throwable) { }
        try {
            h.post {
                try { bridge?.callAttr("stop") } catch (_: Throwable) { }
                try { bridgeMs?.callAttr("stop") } catch (_: Throwable) { }
                try { bridgeO2?.callAttr("stop") } catch (_: Throwable) { }
                thread.quitSafely()
            }
        } catch (_: Throwable) { }
        try { wake?.release() } catch (_: Throwable) { }
        super.onDestroy()
    }
}
