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
import org.json.JSONArray
import java.text.SimpleDateFormat
import java.util.ArrayDeque
import java.util.Date
import java.util.Locale
import java.util.UUID

/**
 * Втори сензор: Movesense MD по GATT Sensor Data Protocol (обикновен Bluetooth LE, без библиотеката на производителя).
 * Работи отделно от Polar H10 и се пуска само ако е включен от страницата "Сензори".
 * Суровите известия отиват към Python (bridge_ms), който ги разчита и брои със същото ядро.
 *
 * ВНИМАНИЕ: писано по документацията, НЕ Е ПРОБВАНО НА ИСТИНСКИ СЕНЗОР.
 */
@SuppressLint("MissingPermission")
class MovesenseClient(private val ctx: Context, private val py: Handler, private val bridge: () -> PyObject?) {

    companion object {
        val SERVICE: UUID = UUID.fromString("34802252-7185-4d5d-b431-630e7050e8f0")
        val WRITE: UUID = UUID.fromString("34800001-7185-4d5d-b431-630e7050e8f0")
        val NOTIFY: UUID = UUID.fromString("34800002-7185-4d5d-b431-630e7050e8f0")
        val CCCD: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
        val BAS: UUID = UUID.fromString("0000180f-0000-1000-8000-00805f9b34fb")
        val LVL: UUID = UUID.fromString("00002a19-0000-1000-8000-00805f9b34fb")
    }

    @Volatile var conn: String = "търся сензора ..."
    @Volatile var connected: Boolean = false
    @Volatile var battery: Int = -1
    @Volatile var batteryAt: String = ""

    private val main = Handler(Looper.getMainLooper())
    private var gatt: BluetoothGatt? = null
    private var wr: BluetoothGattCharacteristic? = null
    private var stopped = false
    private var scanning = false
    private var everConnected = false
    private val ops = ArrayDeque<() -> Boolean>()          // записи и четения - едно по едно
    private var busy = false

    fun start() { stopped = false; scan() }

    fun stop() {
        stopped = true
        main.removeCallbacksAndMessages(null)
        stopScan()
        try { gatt?.close() } catch (_: Throwable) { }
        gatt = null; connected = false; conn = "изключен"
    }

    // ---------- търсене ----------
    private val scanCb = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            val name = (result.scanRecord?.deviceName ?: try { result.device.name } catch (_: Throwable) { null }) ?: return
            if (!name.lowercase(Locale.ROOT).startsWith("movesense") || gatt != null || stopped) return
            stopScan()
            conn = "намерен ($name) - свързвам се ..."
            connect(result.device, name)
        }

        override fun onScanFailed(errorCode: Int) { scanning = false; conn = "търсенето не тръгна (код $errorCode)"; retry(30) }
    }

    private fun scan() {
        if (stopped || scanning || gatt != null) return
        try {
            val sc = ctx.getSystemService(BluetoothManager::class.java).adapter?.bluetoothLeScanner
            if (sc == null) { conn = "Bluetooth е изключен"; retry(30); return }
            scanning = true
            if (!connected) conn = "търся сензора ..."
            sc.startScan(null, ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_POWER).build(), scanCb)
            main.postDelayed({ if (scanning) { stopScan(); if (gatt == null) { conn = "не е намерен - търся пак след 30 сек"; retry(30) } } }, 12000)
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
                    if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                        if (!g.requestMtu(247)) g.discoverServices()
                    } else {
                        dropped(g, if (connected) "няма връзка - чакам сензора" else "свързването не стана (код $status)")
                    }
                }

                override fun onMtuChanged(g: BluetoothGatt, mtu: Int, status: Int) { g.discoverServices() }

                override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
                    val s = g.getService(SERVICE)
                    val w = s?.getCharacteristic(WRITE); val n = s?.getCharacteristic(NOTIFY)
                    if (w == null || n == null) {
                        dropped(g, "сензорът няма услугата за данни на живо (GSP) - трябва друг фърмуер", 120); return
                    }
                    wr = w
                    g.setCharacteristicNotification(n, true)
                    val d = n.getDescriptor(CCCD)
                    if (d == null) { afterSubscribed(g, name); return }
                    @Suppress("DEPRECATION")
                    run { d.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE; if (!g.writeDescriptor(d)) afterSubscribed(g, name) }
                }

                override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) { afterSubscribed(g, name) }

                override fun onCharacteristicWrite(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) { done() }

                @Deprecated("стария вид, за Android под 13")
                override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
                    @Suppress("DEPRECATION") val v = c.value ?: return
                    if (c.uuid == NOTIFY) packet(v)
                }

                override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) {
                    if (c.uuid == NOTIFY) packet(value)
                }

                @Deprecated("стария вид, за Android под 13")
                override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
                    @Suppress("DEPRECATION") val v = c.value
                    if (c.uuid == LVL && status == BluetoothGatt.GATT_SUCCESS && v != null && v.isNotEmpty()) gotBattery(v[0].toInt() and 0xFF)
                    done()
                }

                override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray, status: Int) {
                    if (c.uuid == LVL && status == BluetoothGatt.GATT_SUCCESS && value.isNotEmpty()) gotBattery(value[0].toInt() and 0xFF)
                    done()
                }
            }, BluetoothDevice.TRANSPORT_LE)
        } catch (e: Throwable) { gatt = null; conn = "свързването не стана: " + (e.message ?: e.toString()); retry(15) }
    }

    private var subscribed = false

    private fun afterSubscribed(g: BluetoothGatt, name: String) {
        if (subscribed) return
        subscribed = true
        connected = true; conn = "свързан $name"
        py.post {
            try {
                val b = bridge() ?: return@post
                if (everConnected) b.callAttr("reconnect")
                everConnected = true
                b.callAttr("note", "Movesense", "свързан $name")
                val cmds = JSONArray(b.callAttr("commands").toString())
                main.post {
                    for (i in 0 until cmds.length()) write(cmds.optString(i))
                    readBattery()
                }
            } catch (e: Throwable) { conn = "грешка в сметките: " + (e.message ?: e.toString()) }
        }
    }

    private fun dropped(g: BluetoothGatt, why: String, wait: Int = 8) {
        try { g.close() } catch (_: Throwable) { }
        val was = connected
        gatt = null; wr = null; connected = false; subscribed = false; conn = why
        synchronized(ops) { ops.clear(); busy = false }
        if (was) py.post { try { bridge()?.callAttr("note", "Movesense", "връзката прекъсна") } catch (_: Throwable) { } }
        retry(wait)
    }

    // ---------- данни ----------
    private fun packet(v: ByteArray) {
        val t = System.currentTimeMillis() / 1000.0
        val hex = v.joinToString("") { "%02x".format(it) }
        py.post {
            try {
                val reply = bridge()?.callAttr("feed_packet", hex, t)?.toString() ?: ""
                if (reply.isNotEmpty()) main.post { write(reply) }
            } catch (e: Throwable) { conn = "грешка: " + (e.message ?: e.toString()) }
        }
    }

    private fun write(hex: String) {
        val data = ByteArray(hex.length / 2) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
        op {
            val g = gatt; val c = wr
            if (g == null || c == null) false
            else {
                @Suppress("DEPRECATION")
                run { c.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT; c.value = data; g.writeCharacteristic(c) }
            }
        }
    }

    private fun readBattery() {
        if (stopped) return
        op {
            val g = gatt
            val c = g?.getService(BAS)?.getCharacteristic(LVL)
            if (g == null || c == null) false else g.readCharacteristic(c)
        }
        main.postDelayed({ if (connected) readBattery() }, 10 * 60 * 1000L)
    }

    private fun gotBattery(level: Int) {
        if (level < 0 || level > 100) return
        battery = level; batteryAt = SimpleDateFormat("HH:mm", Locale.US).format(Date())
    }

    private fun op(f: () -> Boolean) { synchronized(ops) { ops.add(f) }; next() }

    private var token = 0

    private fun done() { synchronized(ops) { busy = false; token++ }; next() }

    private fun next() {
        while (true) {
            val f: (() -> Boolean)? = synchronized(ops) { if (busy || ops.isEmpty()) null else { busy = true; ops.poll() } }
            if (f == null) return
            val ok = try { f() } catch (_: Throwable) { false }
            if (ok) {                                         // чака се отговорът (done); ако не дойде до 3 сек - продължаваме
                val mine = synchronized(ops) { token }
                main.postDelayed({ if (synchronized(ops) { busy && token == mine }) done() }, 3000)
                return
            }
            synchronized(ops) { busy = false }               // не тръгна: следващото
        }
    }
}
