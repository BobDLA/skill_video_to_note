
import os
import time
import base64
import logging
import requests
import re
import dashscope
from pathlib import Path
from typing import List
import subprocess
import shutil

from openai import OpenAI
from dashscope.audio.asr import Transcription

from app.transcriber.base import Transcriber
from app.models.transcriber_model import TranscriptSegment, TranscriptResult

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class QwenTranscriber(Transcriber):
    def __init__(self, model: str = "paraformer-v1", api_key: str = None):
        self.model = model
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY")
        if not self.api_key:
            # Fallback to OPENAI_API_KEY if potentially set there
            self.api_key = os.getenv("OPENAI_API_KEY")
            
        if not self.api_key:
            logger.warning("DASHSCOPE_API_KEY not found. QwenTranscriber may fail.")
        
        dashscope.api_key = self.api_key

        # Keep OpenAI client for fallback chunking if needed (optional)
        self.client = OpenAI(
            api_key=self.api_key,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )

    def transcript(self, file_path: str) -> TranscriptResult:
        """
        Transcribe using Qwen/FunASR.
        - If file_path is a URL (http/https/oss), uses DashScope Async API (High Quality, Timestamps).
        - If file_path is local, uses Chunked Sync API (Fallback, Coarse Timestamps).
        """
        logger.info(f"Starting Qwen transcription for: {file_path}")
        
        if file_path.startswith("http://") or file_path.startswith("https://") or file_path.startswith("oss://"):
            return self._transcript_url(file_path)
        else:
            return self._transcript_local_chunked(file_path)

    def _transcript_url(self, file_url: str) -> TranscriptResult:
        logger.info(f"Submitting Async Task for URL: {file_url}")
        try:
            task = Transcription.async_call(
                model=self.model,
                file_urls=[file_url],
                language_hints=['zh', 'en']
            )
            logger.info(f"Task ID: {task.output.task_id}")
            
            status = Transcription.wait(task=task.output.task_id)
            
            if status.output.task_status == 'SUCCEEDED':
                res_url = status.output.results[0]['transcription_url']
                logger.info(f"Transcription succeeded. Fetching result from: {res_url}")
                
                # Fetch JSON result
                r = requests.get(res_url)
                r.raise_for_status()
                data = r.json()
                
                return self._parse_async_result(data)
            else:
                logger.error(f"Task failed: {status.output}")
                # Return empty result strictly? Or raise error?
                return TranscriptResult(language="zh", full_text="", segments=[])
                
        except Exception as e:
            logger.error(f"Async Transcription Error: {e}")
            raise e

    def _parse_async_result(self, data: dict) -> TranscriptResult:
        full_text = ""
        segments: List[TranscriptSegment] = []
        
        # Structure: transcripts -> [ { sentences -> [ { text, begin_time, end_time } ] } ]
        if 'transcripts' in data and len(data['transcripts']) > 0:
            transcript = data['transcripts'][0]
            # full_text = transcript.get('text', "") # usually available
            
            text_parts = []
            if 'sentences' in transcript:
                for s in transcript['sentences']:
                    text = s['text']
                    # Clean SenseVoice tags
                    text = re.sub(r'<\|.*?\|>', '', text)
                    if not text.strip():
                        continue
                        
                    start = s['begin_time'] / 1000.0
                    end = s['end_time'] / 1000.0
                    
                    segments.append(TranscriptSegment(
                        start=start,
                        end=end,
                        text=text
                    ))
                    text_parts.append(text)
            
            full_text = "".join(text_parts)
            
        return TranscriptResult(
            language="zh",
            full_text=full_text,
            segments=segments
        )

    def _transcript_local_chunked(self, file_path: str) -> TranscriptResult:
        """
        Fallback for local files: Chunking strategy using Sync API.
        """
        logger.info(f"Local file detected. Using Chunked Sync Strategy (qwen3-asr-flash).")
        
        # 1. Prepare temp directory for chunks
        file_path_obj = Path(file_path)
        chunk_dir = file_path_obj.parent / f"{file_path_obj.stem}_chunks"
        if chunk_dir.exists():
            shutil.rmtree(chunk_dir)
        chunk_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 2. Split audio using ffmpeg
            logger.info("Splitting audio into chunks...")
            chunk_pattern = str(chunk_dir / "chunk_%03d.mp3")
            # -c:a libmp3lame ensures valid mp3 for API
            cmd = [
                "ffmpeg", "-y", "-i", str(file_path_obj),
                "-f", "segment", "-segment_time", "30",
                "-c:a", "libmp3lame", "-b:a", "32k",
                chunk_pattern
            ]
            
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            chunks = sorted(list(chunk_dir.glob("chunk_*.mp3")))
            logger.info(f"Created {len(chunks)} chunks.")

            full_text_parts = []
            segments: List[TranscriptSegment] = []
            
            # 3. Process each chunk
            for i, chunk in enumerate(chunks):
                chunk_start = i * 30.0
                chunk_end = (i + 1) * 30.0
                
                logger.info(f"Processing chunk {i+1}/{len(chunks)}: {chunk.name}")
                
                text = self._transcribe_one_chunk(chunk)
                time.sleep(0.5) # Avoid rate limits
                
                if text:
                    full_text_parts.append(text)
                    segments.append(TranscriptSegment(
                        start=chunk_start,
                        end=chunk_end,
                        text=text
                    ))
                else:
                    logger.warning(f"Chunk {i+1} returned empty text.")

            full_text = " ".join(full_text_parts)
            
            return TranscriptResult(
                language="zh",
                full_text=full_text,
                segments=segments
            )

        finally:
            if chunk_dir.exists():
                shutil.rmtree(chunk_dir)

    def _transcribe_one_chunk(self, chunk_path: Path) -> str:
        try:
            base64_str = base64.b64encode(chunk_path.read_bytes()).decode()
            data_uri = f"data:audio/mpeg;base64,{base64_str}"

            # Use qwen3-asr-flash for sync calls
            completion = self.client.chat.completions.create(
                model="qwen3-asr-flash", 
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_audio",
                                "input_audio": {
                                    "data": data_uri
                                }
                            }
                        ]
                    }
                ],
                extra_body={
                    "asr_options": {
                        "enable_itn": False
                    }
                }
            )
            return completion.choices[0].message.content
        except Exception as e:
            logger.error(f"Error transcribing chunk {chunk_path}: {e}")
            return ""
