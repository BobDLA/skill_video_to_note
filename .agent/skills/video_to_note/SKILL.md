---
name: video_note_generator
description: Generates detailed, faithful technical notes with screenshots from video URLs or local files using AI transcription and summarization.
---

# Video AI Note Generator

This skill processes video or audio files (local or URL) to generate comprehensive Markdown and DOCX notes. It leverages Qwen/DashScope for transcription and OpenAI-compatible LLMs for summarization. The output includes timestamped screenshots and an appendix with the raw transcript.

## Features

- **Multi-Source Support**: Handles local video/audio files and cloud URLs (OSS, etc.).
- **High-Fidelity Transcription**: Uses Qwen-ASR (SenseVoice) for accurate speech-to-text.
- **Faithful Summarization**: "Detailed" mode strictly adheres to the transcript, preventing hallucinated commands or parameters.
- **Screenshot Integration**: Automatically extracts and embeds screenshots at relevant timestamps.
- **Dual Output**: Generates Markdown (`.md`) and rich Word documents (`.docx`).
- **Transcript Appendix**: Appends the full original ASR text to the end of the DOCX for reference.

## Requirements

The following environment variables must be set (or passed via `.env` file in the scripts directory):
- `DASHSCOPE_API_KEY`: Key for Qwen ASR and compatible LLM services.
- `openai_api_key` / `OPENAI_BASE_URL`: (Optional) If using a different LLM provider.

Dependencies are listed in `scripts/requirements.txt`.

## Usage

Navigate to the `scripts` directory of this skill and run `batch_process.py`.

### Basic Command

```bash
python3 scripts/batch_process.py --input-url <VIDEO_URL_OR_PATH> --output-dir <OUTPUT_PATH> --transcriber qwen --style detailed --screenshot
```

### Arguments

- `--input-url` / `-u`: URL of the video or path to a local directory/file.
- `--output-dir` / `-o`: Directory where results (DOCX, Markdown, Screenshots) will be saved.
- `--transcriber`: ASR backend to use. Recommended: `qwen`.
- `--style`: Note style. Options: `simple`, `detailed` (recommended), `academic`, `creative`.
- `--screenshot`: Flag to enable screenshot extraction and embedding.
- `--model`: (Optional) Specific LLM model to use (default: `qwen-plus-latest` or configured default).
- `--input-markdown`: (Optional) Path to a pre-generated markdown file. Skips transcription/summarization and only performs screenshot insertion and DOCX export.

### Example

```bash
# Process a single remote video
python3 .agent/skills/video_note_generator/scripts/batch_process.py \
    --input-url "https://example.com/video.mp4" \
    --output-dir "./results" \
    --transcriber qwen \
    --style detailed \
    --screenshot

# Process all videos in a local directory
python3 .agent/skills/video_note_generator/scripts/batch_process.py \
    --input-url "/path/to/local/videos/" \
    --output-dir "./results" \
    --transcriber qwen \
    --style detailed \
    --screenshot
```

## Structure

- `scripts/batch_process.py`: Main entry point.
- `scripts/app/`: Core application logic (transcriber, LLM service, note generation).

## Prompts

The following prompts are used by the skill to generate notes. You can use these as a reference when generating notes manually or using an Agent.

### System Prompt
```text
你是一个专业的笔记助手，擅长将视频转录内容整理成清晰、有条理且信息丰富的笔记。

**重要**：当用户要求添加截图标记时，你必须在相关章节后插入 `*Screenshot-[mm:ss]` 格式的标记。这是强制要求，不能忽略。
```

### Detailed Style Prompt (Recommended)
```text
风格要求（详细模式）：
- **严格忠实于原文**：所有内容必须**完全基于视频转录文本**。严禁编造视频中未明确提及的命令、参数、代码或步骤。
- **拒绝臆测**：如果视频中未显示具体配置（如具体的 IP 地址、密码、文件名），请如实描述（例如"输入服务器IP"），**绝不要**自行补充或猜测示例值。
- **详实记录**：在上述约束下，尽可能详细地记录视频中提到的所有操作步骤、解释和逻辑。
- **技术准确**：仅提取**明确展示或口述**的技术细节。
- **步骤还原**：按步骤（Step 1, Step 2...）还原操作流程。
- **结构丰富**：使用多级标题（##, ###, ####），详细的列表，以及引用块来组织内容。
- **完整性**：笔记应该可以替代观看视频，但必须确保信息的真实性。
```

### Screenshot Instruction
```text
8. **截图占位符（强制要求）**：
   你**必须**在笔记中插入适量的截图标记（建议至少 3 个，视视频长度和内容丰富度而定，多者不限），用于从视频中提取关键画面（如：界面演示、代码片段、关键数据、人物出场等）。
   
   **格式与位置规则（严格执行）**：
   1. **格式**：必须严格使用 `*Screenshot-[mm:ss]` 格式（例如 `*Screenshot-[01:23]`）。
   2. **位置**：截图标记必须放在**章节内容的最后**（即该章节所有文字之后），并且前后必须有**空行**分隔。
   3. **时间戳**：使用该章节对应的视频开始时间。

   **正确结构示例**：
   markdown
   ### 章节标题
   - 核心内容点 1
   - 核心内容点 2
   
   *Screenshot-[05:30]
   
   ### 下一个章节
```

### Main User Prompt Structure
```text
请根据以下视频转录内容生成结构化的 Markdown 笔记。

文件名称: {filename}

语言要求：
- 笔记必须使用 **中文** 撰写
- 专有名词、技术术语、品牌名称和人名应适当保留 **英文**

视频分段（格式：开始时间 - 内容）：
---
{segment_text}
---

你的任务：
根据上面的分段转录内容，生成结构化的笔记，遵循以下原则：

1. **完整信息**：记录尽可能多的相关细节，确保内容全面
2. **去除无关内容**：省略广告、填充词、问候语和不相关的言论
3. **保留关键细节**：保留重要事实、示例、结论和建议
4. **可读布局**：使用标题、列表等格式，保持段落简短
5. **数学公式**：视频中提及的数学公式必须保留，并以 LaTeX 语法形式呈现
6. 使用标题层级（##, ###）组织内容
7. 在主要章节后可以添加时间标记，格式：`*Content-[mm:ss]`{screenshot_instruction}
{style_instruction}

输出说明：
- 仅返回最终的 **Markdown 内容**
- **不要**将输出包裹在代码块中（例如：```markdown，```）

请在笔记末尾添加一个 **AI 总结**部分，简要总结整个视频的核心内容。

现在开始生成笔记：
```
