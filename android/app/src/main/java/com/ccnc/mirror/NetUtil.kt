package com.ccnc.mirror

import android.os.Build
import android.provider.Settings
import android.content.Context
import java.net.Inet4Address
import java.net.NetworkInterface

object NetUtil {
    /** All IPv4 addresses of the phone (Wi-Fi, USB tethering and so on) except loopback. */
    fun localIpv4Addresses(): List<String> {
        val result = mutableListOf<String>()
        try {
            for (iface in NetworkInterface.getNetworkInterfaces()) {
                if (!iface.isUp || iface.isLoopback) continue
                for (addr in iface.inetAddresses) {
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        addr.hostAddress?.let { result.add(it) }
                    }
                }
            }
        } catch (_: Exception) {
        }
        return result
    }

    fun deviceName(context: Context): String {
        val name = try {
            Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME)
        } catch (_: Exception) {
            null
        }
        return if (name.isNullOrBlank()) "${Build.MANUFACTURER} ${Build.MODEL}" else name
    }
}
