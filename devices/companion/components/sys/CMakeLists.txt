# The device's system services: its small memory across restarts (store; bond: its days with the
# person), what keeps it standing (crash_guard: the restarts' reasons and the safe mode;
# busy_watch: the tasks that may block long; upkeep: the restarts it makes on its own, at rest)
# and what it costs (cpu_census: each task's share of its core; memory_census: how the memory
# stands, and in a measurement build what a session leaves allocated; power: the processor's
# speed, held full by whoever works). src/ is portable and runs in the host tests; port/ is the
# ESP-IDF side.
idf_component_register(
    SRCS "src/bond.c" "src/busy_watch.c" "src/cpu_census.c" "src/crash_guard.c" "src/upkeep.c"
         "port/cpu_census_log.c" "port/memory_census.c" "port/power.c" "port/store.c"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES app_config esp_pm esp_timer nvs_flash
)
