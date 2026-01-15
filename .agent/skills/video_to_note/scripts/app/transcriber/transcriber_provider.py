import os
from app.transcriber.base import Transcriber
from app.transcriber.fast_whisper import FastWhisperTranscriber
from app.transcriber.dashscope_transcriber import DashScopeTranscriber
try:
    from app.transcriber.qwen_transcriber import QwenTranscriber
except ImportError:
    QwenTranscriber = None

from app.utils.logger import get_logger

logger = get_logger(__name__)

# 支持的转录器类型
_transcribers = {
    "fast-whisper": FastWhisperTranscriber,
    "dashscope": DashScopeTranscriber,
    "qwen": QwenTranscriber, # Now using dedicated class with chunking
}


def get_transcriber(transcriber_type: str = "fast-whisper") -> Transcriber:
    """
    获取转录器实例
    
    :param transcriber_type: 转录器类型
    :return: Transcriber 实例
    """
    logger.info(f"Requests transcriber: {transcriber_type}")

    if transcriber_type in ["dashscope", "qwen"]:
         # Check API Key
         # import os removed to avoid shadowing
         if not os.getenv("DASHSCOPE_API_KEY") and not os.getenv("OPENAI_API_KEY"):
             logger.warning(f"No API Key found for {transcriber_type}, falling back to 'fast-whisper'")
             transcriber_type = "fast-whisper"

    if transcriber_type not in _transcribers:
        # 默认回退到 fast-whisper 或者抛出错误？
        # 为了兼容性，如果未知则尝试 defaults
        logger.warning(f"未知转录器类型 '{transcriber_type}', 回退到 'fast-whisper'")
        transcriber_type = "fast-whisper"
    
    transcriber_cls = _transcribers[transcriber_type]
    
    # 根据类型初始化
    if transcriber_type == "fast-whisper":
        model_size = os.getenv("WHISPER_MODEL_SIZE", "base")
        device = os.getenv("WHISPER_DEVICE", "cpu")
        return transcriber_cls(model_size=model_size, device=device)
    
    if transcriber_type in ["dashscope", "qwen"]:
        # 允许从环境变量覆盖模型
        model = os.getenv("DASHSCOPE_ASR_MODEL", "sensevoice-v1")
        return transcriber_cls(model=model)
    
    return transcriber_cls()

