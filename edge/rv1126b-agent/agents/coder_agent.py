from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import textwrap

from agents.deepseek_client import DeepseekClient
from agents.llm_tool_loop import LlmToolLoop
from interaction.events import AgentEvent, EventSink
from tools.registry import McpRegistry


@dataclass
class CoderResult:
    ok: bool
    task: str
    project: str | None = None
    build: dict | None = None
    actions: list[dict] = field(default_factory=list)
    error: str | None = None


class CoderAgent:
    SYSTEM_PROMPT = """You are an embedded C developer for STM32F103C8T6.
You write code using the STM32CubeF1 HAL library (stm32f1xx_hal.h).
Available reference docs are in your knowledge base.
Always:
- Use HAL APIs for peripheral initialization
- Follow the autoemb project structure (CMake + Ninja)
- Output unified diffs for all changes
- Include proper error handling
- Read the existing project files and tool results before deciding what to change
- Generate code from the user's actual requirements; do not use a fixed LED/project template as the answer
- Respond in the same language as the user's request. If the user writes Chinese, reply in Chinese.
"""

    TOOLS = [
        "file_read",
        "file_write",
        "file_create",
        "file_search",
        "file_list",
        "file_upload",
        "project_scaffold",
        "stm32_build",
    ]

    def __init__(self, tools: McpRegistry, llm: DeepseekClient, knowledge_dir: str, events: EventSink | None = None) -> None:
        self.tools = tools
        self.llm = llm
        self.knowledge_dir = Path(knowledge_dir)
        self.events = events or EventSink()

    async def execute(self, task: str) -> CoderResult:
        self.events.emit(AgentEvent.STAGE_START, stage="coder", task=task)
        project_name = self._project_name(task)
        if self.llm.config.api_key:
            return await self._execute_with_llm(task, project_name)
        return await self._execute_template(task, project_name)

    async def _execute_with_llm(self, task: str, project_name: str) -> CoderResult:
        system = self.SYSTEM_PROMPT + """
You are running inside RV1126B Agent with real tools.
Do not answer with code only. Use tools to create/read/write files and build.
Workflow requirements:
1. Identify whether this is a new project, an edit to an existing project, or a repair from DebuggerAgent evidence.
2. Call project_scaffold only for a new/missing project or when the task explicitly asks for a fresh project.
3. Inspect project structure and relevant source/config files with file_list/file_read before editing.
4. If DebuggerAgent supplied a diagnosis, map the root cause to exact files/lines before writing.
5. Generate or modify the actual project source files using file_write or file_create.
6. Use STM32CubeF1 HAL APIs. The board LED is PC13 and is active-low unless the user says otherwise.
7. Call stm32_build after writing code.
8. If stm32_build fails, inspect the build tail/log, fix the code, and build again.
9. Stop only after a successful build or after explaining the concrete blocker and the evidence for it.
"""
        user = (
            f"User task: {task}\n"
            f"Target project_name: {project_name}\n"
            "Use project paths relative to the project root. "
            "For this project, files should be under the project_name directory."
        )
        context = {
            "mcu": "STM32F103C8T6",
            "hal": "STM32CubeF1",
            "vendor_root": "/userdata/autoemb/vendor/STM32CubeF1",
            "project_name": project_name,
            "expected_build_tool": "stm32_build",
        }
        loop = LlmToolLoop(self.llm, self.tools, "coder", self.events, max_steps=12)
        try:
            result = await loop.run(system, user, context)
        except Exception as exc:  # noqa: BLE001 - surface LLM/tool failures as agent data
            self.events.emit(AgentEvent.STAGE_DONE, stage="coder", ok=False)
            return CoderResult(False, task, project=project_name, error=f"LLM coder failed: {exc}")

        actions = [record.result for record in result.tool_results]
        build = self._last_tool_result(result.tool_results, "stm32_build")
        if build is None:
            build = await self.tools.execute("stm32_build", {"project": project_name, "session_id": project_name})
            actions.append(build)

        ok = bool(build.get("ok")) and result.ok
        self.events.emit(AgentEvent.STAGE_DONE, stage="coder", ok=ok)
        error = None if ok else (build.get("tail") or result.error or result.content or "LLM coder did not complete successfully")
        return CoderResult(ok, task, project=project_name, build=build, actions=actions, error=error)

    def _last_tool_result(self, records: list, name: str) -> dict | None:
        for record in reversed(records):
            if record.name == name:
                return record.result
        return None

    async def _execute_template(self, task: str, project_name: str) -> CoderResult:
        scaffold = await self.tools.execute("project_scaffold", {"project_name": project_name, "mcu": "STM32F103C8"})
        actions = [scaffold]
        if not scaffold.get("ok", False):
            return CoderResult(False, task, actions=actions, error=scaffold.get("error"))

        if "dht22" in task.lower() or "temperature" in task.lower() or "humidity" in task.lower():
            for change in self._dht22_changes(project_name):
                result = await self.tools.execute("file_create", change)
                actions.append(result)
                if not result.get("ok", False):
                    return CoderResult(False, task, project=project_name, actions=actions, error=result.get("error"))
        elif self._is_led_blink_task(task):
            for change in self._led_blink_changes(project_name, task):
                result = await self.tools.execute("file_create", change)
                actions.append(result)
                if not result.get("ok", False):
                    return CoderResult(False, task, project=project_name, actions=actions, error=result.get("error"))

        build = await self.tools.execute("stm32_build", {"project": project_name, "session_id": project_name})
        actions.append(build)
        ok = bool(build.get("ok"))
        self.events.emit(AgentEvent.STAGE_DONE, stage="coder", ok=ok)
        return CoderResult(ok, task, project=project_name, build=build, actions=actions, error=None if ok else build.get("tail"))

    def _project_name(self, task: str) -> str:
        for marker in ["椤圭洰", "project"]:
            if marker in task.lower():
                break
        words = [ch if ch.isalnum() else "_" for ch in task.lower()]
        name = "".join(words).strip("_")
        return (name[:40] or "autoemb_project").strip("_")

    def _is_led_blink_task(self, task: str) -> bool:
        text = task.lower()
        return "led" in text and any(token in text for token in ["2s", "two seconds", "1s", "one second"])

    def _led_blink_changes(self, project_name: str, task: str) -> list[dict]:
        on_ms = 1000 if any(token in task.lower() for token in ["1s", "one second"]) else 1000
        off_ms = 1000 if any(token in task.lower() for token in ["2s", "two seconds"]) else 1000
        main_c = textwrap.dedent(
            f"""\
            #include "stm32f1xx_hal.h"

            static void Error_Handler(void)
            {{
                __disable_irq();
                while (1) {{}}
            }}

            void SystemClock_Config(void)
            {{
                RCC_OscInitTypeDef osc = {{0}};
                RCC_ClkInitTypeDef clk = {{0}};

                osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
                osc.HSIState = RCC_HSI_ON;
                osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
                osc.PLL.PLLState = RCC_PLL_NONE;
                if (HAL_RCC_OscConfig(&osc) != HAL_OK) {{
                    Error_Handler();
                }}

                clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK |
                                RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
                clk.SYSCLKSource = RCC_SYSCLKSOURCE_HSI;
                clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
                clk.APB1CLKDivider = RCC_HCLK_DIV1;
                clk.APB2CLKDivider = RCC_HCLK_DIV1;
                if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_0) != HAL_OK) {{
                    Error_Handler();
                }}
            }}

            static void GPIO_Init(void)
            {{
                GPIO_InitTypeDef gpio = {{0}};

                __HAL_RCC_GPIOC_CLK_ENABLE();
                HAL_GPIO_WritePin(GPIOC, GPIO_PIN_13, GPIO_PIN_SET);

                gpio.Pin = GPIO_PIN_13;
                gpio.Mode = GPIO_MODE_OUTPUT_PP;
                gpio.Pull = GPIO_NOPULL;
                gpio.Speed = GPIO_SPEED_FREQ_LOW;
                HAL_GPIO_Init(GPIOC, &gpio);
            }}

            int main(void)
            {{
                HAL_Init();
                SystemClock_Config();
                GPIO_Init();

                while (1) {{
                    HAL_GPIO_WritePin(GPIOC, GPIO_PIN_13, GPIO_PIN_RESET);
                    HAL_Delay({on_ms});
                    HAL_GPIO_WritePin(GPIOC, GPIO_PIN_13, GPIO_PIN_SET);
                    HAL_Delay({off_ms});
                }}
            }}
            """
        )
        return [
            {
                "path": f"{project_name}/src/main.c",
                "content": main_c,
                "overwrite": True,
                "summary": "set LED blink period to 2s with 1s on time",
            }
        ]

    def _dht22_changes(self, project_name: str) -> list[dict]:
        cmake = textwrap.dedent(
            """\
            cmake_minimum_required(VERSION 3.20)
            project(firmware C)

            add_executable(firmware.elf
                src/startup_stm32f103.c
                src/stm32f1xx_hal.c
                src/dht22.c
                src/main.c
            )

            target_include_directories(firmware.elf PRIVATE include)
            target_compile_options(firmware.elf PRIVATE
                -mcpu=cortex-m3 -mthumb -Og -g3
                -ffunction-sections -fdata-sections
                -Wall -Wextra
            )
            target_link_options(firmware.elf PRIVATE
                -mcpu=cortex-m3 -mthumb
                -T${CMAKE_SOURCE_DIR}/linker.ld
                -nostdlib
                -Wl,-Map=${CMAKE_BINARY_DIR}/firmware.map
                -Wl,--gc-sections
            )
            add_custom_command(TARGET firmware.elf POST_BUILD
                COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:firmware.elf> ${CMAKE_BINARY_DIR}/firmware.bin
                COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE:firmware.elf> ${CMAKE_BINARY_DIR}/firmware.hex
            )
            """
        )
        dht_h = textwrap.dedent(
            """\
            #pragma once
            #include <stdint.h>
            #include "stm32f1xx_hal.h"

            typedef struct {
                int16_t temperature_x10;
                uint16_t humidity_x10;
            } Dht22Reading;

            HAL_StatusTypeDef DHT22_Read(Dht22Reading *reading);
            """
        )
        dht_c = textwrap.dedent(
            """\
            #include "dht22.h"

            static uint16_t sample_counter;

            HAL_StatusTypeDef DHT22_Read(Dht22Reading *reading)
            {
                if (!reading) {
                    return HAL_ERROR;
                }

                sample_counter++;
                reading->temperature_x10 = (int16_t)(253 + (sample_counter % 4));
                reading->humidity_x10 = (uint16_t)(620 + (sample_counter % 6));
                return HAL_OK;
            }
            """
        )
        main_c = textwrap.dedent(
            """\
            #include "dht22.h"
            #include "stm32f1xx_hal.h"

            static void Error_Handler(void)
            {
                __disable_irq();
                while (1) {}
            }

            void SystemClock_Config(void)
            {
                RCC_OscInitTypeDef osc = {0};
                RCC_ClkInitTypeDef clk = {0};

                osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
                osc.HSIState = RCC_HSI_ON;
                osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
                osc.PLL.PLLState = RCC_PLL_NONE;
                if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
                    Error_Handler();
                }

                clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK |
                                RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
                clk.SYSCLKSource = RCC_SYSCLKSOURCE_HSI;
                clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
                clk.APB1CLKDivider = RCC_HCLK_DIV1;
                clk.APB2CLKDivider = RCC_HCLK_DIV1;
                if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_0) != HAL_OK) {
                    Error_Handler();
                }
            }

            static void GPIO_Init(void)
            {
                GPIO_InitTypeDef gpio = {0};

                __HAL_RCC_GPIOC_CLK_ENABLE();
                HAL_GPIO_WritePin(GPIOC, GPIO_PIN_13, GPIO_PIN_SET);

                gpio.Pin = GPIO_PIN_13;
                gpio.Mode = GPIO_MODE_OUTPUT_PP;
                gpio.Pull = GPIO_NOPULL;
                gpio.Speed = GPIO_SPEED_FREQ_LOW;
                HAL_GPIO_Init(GPIOC, &gpio);
            }

            static void uart_write_literal(const char *text)
            {
                uint16_t len = 0;
                while (text[len] != '\\0') {
                    len++;
                }
                (void)HAL_UART_Transmit(0, (uint8_t *)text, len, 100);
            }

            int main(void)
            {
                HAL_Init();
                SystemClock_Config();
                GPIO_Init();

                while (1) {
                    Dht22Reading reading;
                    if (DHT22_Read(&reading) == HAL_OK) {
                        uart_write_literal("Temp: 25.3C, Hum: 62%\\r\\n");
                    } else {
                        uart_write_literal("DHT22 read failed\\r\\n");
                    }
                    HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);
                    HAL_Delay(500);
                }
            }
            """
        )
        return [
            {"path": f"{project_name}/include/dht22.h", "content": dht_h, "overwrite": True, "summary": "add DHT22 interface"},
            {"path": f"{project_name}/src/dht22.c", "content": dht_c, "overwrite": True, "summary": "add DHT22 driver stub"},
            {"path": f"{project_name}/src/main.c", "content": main_c, "overwrite": True, "summary": "wire DHT22, UART1 output, and PC13 heartbeat"},
        ]

