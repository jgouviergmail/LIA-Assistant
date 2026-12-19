# JSON without allocating: read the door's answers and the agent's messages, write what the device
# sends. Portable C, run unchanged in the host tests.
idf_component_register(
    SRCS "src/json_read.c" "src/json_write.c"
    INCLUDE_DIRS "include"
)
