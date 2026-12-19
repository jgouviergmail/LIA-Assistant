/* sys - the device's small memory across restarts (see store.h). */
#include "sys/store.h"

#include "nvs.h"
#include "nvs_flash.h"

/** Where the device's own values live in the key-value partition. */
#define STORE_NAMESPACE "companion"

esp_err_t store_init(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        /* A partition the firmware cannot use is cleared: it holds nothing that cannot be set
         * again (the Wi-Fi keeps nothing there, the device's values fall back to defaults). */
        err = nvs_flash_erase();
        if (err == ESP_OK) {
            err = nvs_flash_init();
        }
    }
    return err;
}

uint8_t store_get_u8(const char *key, uint8_t fallback)
{
    nvs_handle_t handle;
    if (nvs_open(STORE_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        return fallback; /* nothing written yet */
    }
    uint8_t value = fallback;
    if (nvs_get_u8(handle, key, &value) != ESP_OK) {
        value = fallback;
    }
    nvs_close(handle);
    return value;
}

esp_err_t store_set_u8(const char *key, uint8_t value)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(STORE_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        return err;
    }
    uint8_t kept = 0;
    if (nvs_get_u8(handle, key, &kept) != ESP_OK || kept != value) {
        err = nvs_set_u8(handle, key, value);
        if (err == ESP_OK) {
            err = nvs_commit(handle);
        }
    }
    nvs_close(handle);
    return err;
}

bool store_get_str(const char *key, char *out, size_t size)
{
    if (out == NULL || size == 0) {
        return false;
    }
    out[0] = '\0';
    nvs_handle_t handle;
    if (nvs_open(STORE_NAMESPACE, NVS_READONLY, &handle) != ESP_OK) {
        return false; /* nothing written yet */
    }
    size_t length = size;
    const bool found = nvs_get_str(handle, key, out, &length) == ESP_OK && out[0] != '\0';
    nvs_close(handle);
    if (!found) {
        out[0] = '\0';
    }
    return found;
}

esp_err_t store_set_str(const char *key, const char *value)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(STORE_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        return err;
    }
    err = nvs_set_str(handle, key, value);
    if (err == ESP_OK) {
        err = nvs_commit(handle);
    }
    nvs_close(handle);
    return err;
}

esp_err_t store_erase(const char *key)
{
    nvs_handle_t handle;
    esp_err_t err = nvs_open(STORE_NAMESPACE, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        return err;
    }
    err = nvs_erase_key(handle, key);
    if (err == ESP_OK) {
        err = nvs_commit(handle);
    } else if (err == ESP_ERR_NVS_NOT_FOUND) {
        err = ESP_OK; /* nothing to forget */
    }
    nvs_close(handle);
    return err;
}
