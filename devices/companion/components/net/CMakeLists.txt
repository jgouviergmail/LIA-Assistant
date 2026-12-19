# The device's connection: Wi-Fi, the time, HTTP to LIA. src/ is portable (which network, which
# address, times of day) and runs in the host tests; port/ is the ESP-IDF side.
idf_component_register(
    SRCS "src/wifi_policy.c" "src/url_policy.c" "src/daytime.c" "port/net.c" "port/http.c"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES app_config board esp_wifi esp_netif esp_event esp_http_client esp-tls mbedtls
                  nvs_flash esp_timer lwip
)
