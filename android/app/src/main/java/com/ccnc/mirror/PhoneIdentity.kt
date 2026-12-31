package com.ccnc.mirror

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.spec.ECGenParameterSpec
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.security.auth.x500.X500Principal

/**
 * The phone's own certificate for encrypting the connection. It is created once and its private
 * key never leaves Android Keystore. Uninstalling the app deletes it.
 */
object PhoneIdentity {
    private const val STORE = "AndroidKeyStore"
    private const val ALIAS = "ccnc-tls"

    fun sslContext(): SSLContext {
        val store = KeyStore.getInstance(STORE).apply { load(null) }
        if (!store.containsAlias(ALIAS)) createKey()
        val managers = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
            .apply { init(store, null) }
            .keyManagers
        return SSLContext.getInstance("TLS").apply { init(managers, null, null) }
    }

    private fun createKey() {
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            // TLS signs a digest it has already computed, hence DIGEST_NONE.
            .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256)
            .setCertificateSubject(X500Principal("CN=CCnC"))
            .setCertificateSerialNumber(BigInteger.ONE)
            .build()
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, STORE).run {
            initialize(spec)
            generateKeyPair()
        }
    }
}
