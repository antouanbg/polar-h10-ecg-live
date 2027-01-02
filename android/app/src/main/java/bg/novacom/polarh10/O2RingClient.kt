package bg.novacom.polarh10

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Handler
import android.os.Looper
import com.chaquo.python.PyObject
import java.util.Locale
import java.util.UUID

/**
 * Трети сензор: пръстен за кислород Wellue/Viatom O2Ring по обикновен Bluetooth LE.
 * На всеки 2 секунди се пише кратка заявка и пръстенът отговаря с известие: кислород, пулс, движение, батерия.
 * Известията отиват към Python (bridge_o2), който ги разчита, записва и смята. Работи отделно от ЕКГ сензорите.
 * Пръстенът държи само една връзка: докато е свързан тук, приложението ViHealth не може да го вижда (и обратно).
 *
 * Протоколът е прочетен от проекта viatom-ble (лиценз MIT). Връзката и стойностите на живо са потвърдени на истински пръстен (O2Ring 2279) на 02.01.2027.
 */
@SuppressLint("MissingPermission")
class O2RingClient(private val ctx: Context, private val py: Handler, private val bridge: () -> PyObject?) {

    companion object {
        val SERVICE: UUID = UUID.fromString("14839ac4-7d7e-415c-9a42-167340cf2339")
        const val WRITE_PREFIX = "8b00ace7"
        val CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
        val NAMES = listOf("o2ring", "o2 ", "o2m", "oxylink", "sleepo2", "sleepu", "wearo2", "kidso2", "babyo2", "checko2", "oxyfit", "po1", "po2", "po3", "po4")
        const val PERIOD_MS = 2000L
    }

    @Volatile var conn: String = "търся пръстена ..."
    @Volatile var connected: Boolean = false

    private val main = Handler(Looper.getMainLooper())
    private var gatt: BluetoothGatt? = null
    private var wr: BluetoothGattCharacteristic? = null
    private var noResponse = false
    private var stopped = false
    private var scanning = false
    private var everConnected = false
    private var subscribed = false
    private var lastData = 0L
    private var request = ByteArray(0)

    fun start() {
        stopped = false
        py.post {
            try {
                val hex = bridge()?.callAttr("request")?.toString() ?: "aa17e8000000001b"
                request = ByteArray(hex.length / 2) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
            } catch (_: Throwable) { }
            main.post { scan() }
        }
    }

    fun stop() {
        stopped = true
        main.removeCallbacksAndMessages(null)
        stopScan()
        try { gatt?.close() } catch (_: Throwable) { }
        gatt = null; wr = null; connected = false; subscribed = false; conn = "изключен"
    }

    // ---------- търсене ----------
    private val scanCb = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            if (gatt != null || stopped) return
            val name = (result.scanRecord?.deviceName ?: try { result.device.name } catch (_: Throwable) { null }) ?: ""
            val low = name.lowercase(Locale.ROOT)
            val byName = low.isNotEmpty() && NAMES.any { low.startsWith(it) }
            val byService = result.scanRecord?.serviceUuids?.any { it.uuid == SERVICE } == true
            if (!byName && !byService) return
            stopScan()
            val shown = if (name.isEmpty()) "пръстен" else name
            conn = "намерен ($shown) - свързвам се ..."
            connect(result.device, shown)
        }

        override fun onScanFailed(errorCode: Int) { scanning = false; conn = "търсенето не тръгна (код $errorCode)"; retry(30) }
    }

    private fun scan() {
        if (stopped || scanning || gatt != null) return
        try {
            val sc = ctx.getSystemService(BluetoothManager::class.java).adapter?.bluetoothLeScanner
            if (sc == null) { conn = "Bluetooth е изключен"; retry(30); return }
            scanning = true
            if (!connected) conn = "търся пръстена ..."
            sc.startScan(null, ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_POWER).build(), scanCb)
            main.postDelayed({ if (scanning) { stopScan(); if (gatt == null) { conn = "не е намерен (на пръста ли е? затворено ли е ViHealth?) - търся пак след 30 сек"; retry(30) } } }, 12000)
        } catch (e: Throwable) { scanning = false; conn = "търсенето не тръгна: " + (e.message ?: e.toString()); retry(30) }
    }

    private fun stopScan() {
        if (!scanning) return
        scanning = false
        try { ctx.getSystemService(BluetoothManager::class.java).adapter?.bluetoothLeScanner?.stopScan(scanCb) } catch (_: Throwable) { }
    }

    private fun retry(sec: Int) { if (!stopped) main.postDelayed({ scan() }, sec * 1000L) }

    // ---------- връзка ----------
    private fun connect(dev: BluetoothDevice, name: String) {
        try {
            gatt = dev.connectGatt(ctx, false, object : BluetoothGattCallback() {
                override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
                    if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) g.discoverServices()
                    else dropped(g, if (connected) "няма връзка - чакам пръстена" else "свързването не стана (код $status)")
                }

                override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
                    val s = g.getService(SERVICE)
                    if (s == null) { dropped(g, "това устройство няма услугата на O2Ring", 120); return }
                    var w: BluetoothGattCharacteristic? = null; var n: BluetoothGattCharacteristic? = null
                    val wMask = BluetoothGattCharacteristic.PROPERTY_WRITE or BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE
                    val nMask = BluetoothGattCharacteristic.PROPERTY_NOTIFY or BluetoothGattCharacteristic.PROPERTY_INDICATE
                    for (c in s.characteristics) {
                        if (w == null && c.uuid.toString().lowercase(Locale.ROOT).startsWith(WRITE_PREFIX) && (c.properties and wMask) != 0) w = c
                    }
                    if (w == null) for (c in s.characteristics) if ((c.properties and wMask) != 0) { w = c; break }
                    for (c in s.characteristics) if ((c.properties and nMask) != 0) { if (n == null || c === w) n = c }
                    if (w == null || n == null) { dropped(g, "не намирам характеристиките за данни на пръстена", 120); return }
                    wr = w
                    noResponse = (w.properties and BluetoothGattCharacteristic.PROPERTY_WRITE) == 0
                    g.setCharacteristicNotification(n, true)
                    val d = n.getDescriptor(CCCD)
                    if (d == null) { afterSubscribed(name); return }
                    val indicate = (n.properties and BluetoothGattCharacteristic.PROPERTY_NOTIFY) == 0
                    @Suppress("DEPRECATION")
                    run {
                        d.value = if (indicate) BluetoothGattDescriptor.ENABLE_INDICATION_VALUE else BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                        if (!g.writeDescriptor(d)) afterSubscribed(name)
                    }
                }

                override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) { afterSubscribed(name) }

                @Deprecated("стария вид, за Android под 13")
                override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
                    @Suppress("DEPRECATION") val v = c.value ?: return
                    packet(v)
                }

                override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) { packet(value) }
            }, BluetoothDevice.TRANSPORT_LE)
        } catch (e: Throwable) { gatt = null; conn = "свързването не стана: " + (e.message ?: e.toString()); retry(15) }
    }

    private fun afterSubscribed(name: String) {
        if (subscribed) return
        subscribed = true
        connected = true; conn = "свързан $name"; lastData = System.currentTimeMillis()
        py.post {
            try {
                val b = bridge() ?: return@post
                if (everConnected) b.callAttr("reconnect")
                everConnected = true
                b.callAttr("note", "O2Ring", "свързан $name")
            } catch (e: Throwable) { conn = "грешка в сметките: " + (e.message ?: e.toString()) }
        }
        main.post { poll() }
    }

    private fun dropped(g: BluetoothGatt, why: String, wait: Int = 8) {
        try { g.close() } catch (_: Throwable) { }
        val was = connected
        gatt = null; wr = null; connected = false; subscribed = false; conn = why
        if (was) py.post { try { bridge()?.callAttr("note", "O2Ring", "връзката прекъсна") } catch (_: Throwable) { } }
        retry(wait)
    }

    // ---------- данни ----------
    /** Заявка за текущите стойности на всеки 2 сек; ако 30 сек няма отговор, връзката се прави наново. */
    private fun poll() {
        if (stopped || !connected) return
        val g = gatt; val c = wr
        if (g != null && c != null && request.isNotEmpty()) {
            if (System.currentTimeMillis() - lastData > 30000) { dropped(g, "пръстенът не отговаря - свързвам се наново"); return }
            // Какво да се прати решава мостът: обикновено искане за показанията, при свързване - проверка и сверяване на часовника.
            py.post {
                var req = request
                try {
                    val hex = bridge()?.callAttr("request")?.toString()
                    if (hex != null && hex.length >= 16) req = ByteArray(hex.length / 2) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
                } catch (_: Throwable) { }
                main.post { write(req, 0) }
            }
        }
        main.postDelayed({ poll() }, PERIOD_MS)
    }

    /** Праща на парчета по 20 байта (толкова минава в едно писане); дългото искане за часовника е 41 байта. */
    private fun write(data: ByteArray, from: Int) {
        if (stopped || !connected || from >= data.size) return
        val g = gatt ?: return; val c = wr ?: return
        val end = minOf(data.size, from + 20)
        try {
            @Suppress("DEPRECATION")
            run {
                c.writeType = if (noResponse) BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE else BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
                c.value = data.copyOfRange(from, end); g.writeCharacteristic(c)
            }
        } catch (_: Throwable) { }
        if (end < data.size) main.postDelayed({ write(data, end) }, 150)
    }

    private fun packet(v: ByteArray) {
        lastData = System.currentTimeMillis()
        val t = lastData / 1000.0
        val hex = v.joinToString("") { "%02x".format(it) }
        py.post {
            try { bridge()?.callAttr("feed_packet", hex, t) } catch (e: Throwable) { conn = "грешка: " + (e.message ?: e.toString()) }
        }
    }
}
