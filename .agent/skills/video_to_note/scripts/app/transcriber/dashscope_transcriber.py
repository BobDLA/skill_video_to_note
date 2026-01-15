
import os
import json
import logging
from typing import List, Optional
from pathlib import Path
from http import HTTPStatus
import dashscope
from dashscope.audio.asr import Transcription

from app.transcriber.base import Transcriber
from app.models.transcriber_model import TranscriptResult, TranscriptSegment
from app.utils.logger import get_logger

logger = get_logger(__name__)

class DashScopeTranscriber(Transcriber):
    """使用阿里云 DashScope (SenseVoice) 进行音频转录"""
    
    def __init__(self, model: str = "sensevoice-v1", api_key: str = None):
        self.model = model
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY")
        
        if not self.api_key:
            # 尝试使用 OPENAI_API_KEY 作为备选 (如果用户混用了)
            self.api_key = os.getenv("OPENAI_API_KEY")
            if not self.api_key:
                logger.warning("未检测到 DASHSCOPE_API_KEY，DashScope 转录可能失败")
        
        dashscope.api_key = self.api_key

    def transcript(self, file_path: str) -> TranscriptResult:
        """
        使用 SenseVoice 转录音频
        """
        logger.info(f"开始 DashScope 转录 ({self.model}): {file_path}")
        
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"音频文件不存在: {file_path}")

        try:
            # SenseVoice 调用方式
            # 这里的调用方式参考 DashScope 官方 SenseVoice Python SDK 文档
            # 使用同步调用更为简单，SenseVoice 速度很快
            logger.info("正在调用 SenseVoice API...")
            
            # 重新查阅: SenseVoice-Small 可以使用 Transcription.call (synchronous)
            response = dashscope.audio.asr.Transcription.call(
                model=self.model,
                file_urls=[Path(file_path).resolve().as_uri()],
                language_hints=['zh', 'en'],  # 默认中英文
                timestamp_alignment=True,  # 需要时间戳
            )
            
            if response.status_code == HTTPStatus.OK:
                # 处理结果
                # response 是一个 object，包含 output
                logger.info("DashScope API 调用成功")
                return self._parse_response(response)
            else:
                logger.error(f"DashScope API 错误: {response.code} - {response.message}")
                raise Exception(f"DashScope 转录失败: {response.message}")

        except Exception as e:
            logger.error(f"DashScope 转录过程发生异常: {e}")
            raise

    def _parse_response(self, response) -> TranscriptResult:
        """解析 DashScope 响应"""
        # 结构通常是 response.output[0]['sentences'] 或 similar
        # SenseVoice 的返回结构可能略有不同，通常是在 results 中
        logger.info(f"DashScope Response Output: {response.output}")
        
        # 假设是标准 asr 响应
        try:
            # 检查结果
            if response.output is None:
                 logger.error(f"DashScope Response Output is None. Full response: {response}")
                 return TranscriptResult(language="unknown", full_text="", segments=[])

            result = None
            if isinstance(response.output, list):
                if len(response.output) > 0:
                    result = response.output[0]
            elif isinstance(response.output, dict):
                result = response.output
            else:
                 # 可能是 object?
                 result = response.output
            
            if not result:
                return TranscriptResult(language="unknown", full_text="", segments=[])

            
            # 提取完整文本
            full_text = ""
            if 'text' in result:
                full_text = result['text']
            
            segments = []
            
            # 提取 sentences/segments
            # SenseVoice 可能返回 'sentences' 字段带有 timestamp
            sentence_list = result.get('sentences', [])
            
            if not sentence_list and 'timestamp_alignment' not in result:
                 # 如果没有句子级时间戳，尝试构建一个整体 segment
                 segments.append(TranscriptSegment(start=0.0, end=0.0, text=full_text))
            
            for sent in sentence_list:
                start_time = sent.get('begin_time', 0) / 1000.0  # 毫秒转秒
                end_time = sent.get('end_time', 0) / 1000.0
                text = sent.get('text', '')
                
                segments.append(TranscriptSegment(
                    start=start_time,
                    end=end_time,
                    text=text
                ))
            
            return TranscriptResult(
                language="zh", # 暂时默认 zh，或者从 response 中获取 (result.get('language')?)
                full_text=full_text,
                segments=segments
            )
            
        except Exception as e:
            logger.error(f"解析 DashScope 响应失败: {e} - Response: {response}")
            raise

from pathlib import Path
