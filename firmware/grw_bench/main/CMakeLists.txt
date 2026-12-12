idf_component_register(SRCS bench.c grw_core.c ../../components/asr/fasr_dot_s3.S
                       PRIV_REQUIRES esp_timer esp_partition spi_flash heap)
target_compile_options(${COMPONENT_LIB} PRIVATE -O2)
if(GRW_BLOB_OFF)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE GRW_BLOB_OFF=${GRW_BLOB_OFF})
endif()
