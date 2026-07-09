# AutoEmb Project Spec

Projects are stored under the configured project root and use this structure:

```text
project/
├── autoemb.yaml
├── CMakeLists.txt
├── toolchain.cmake
├── linker.ld
├── include/
└── src/
```

Builds use CMake + Ninja and produce:

- `firmware.elf`
- `firmware.bin`
- `firmware.hex`
- `firmware.map`

The default MCU is STM32F103C8T6. Generated application code should use the HAL API surface in `stm32f1xx_hal.h`.

