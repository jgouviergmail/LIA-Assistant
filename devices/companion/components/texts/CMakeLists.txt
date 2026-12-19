# Every text the companion shows, in the six languages of LIA. Portable: it runs in the host
# tests. src/texts_data.c and include/texts/texts_ids.h are generated from resources/texts.json
# by tools/glyphs/bake.ps1.
idf_component_register(
    SRCS "src/texts.c" "src/texts_data.c"
    INCLUDE_DIRS "include"
)
