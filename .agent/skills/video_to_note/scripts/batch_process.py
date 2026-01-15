
import os
import sys
import argparse
import logging
import uuid
import glob
import hashlib
import urllib.parse
from pathlib import Path
from unittest.mock import MagicMock
from dotenv import load_dotenv

# Optional dependencies
try:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
except ImportError:
    Document = None

try:
    from PIL import Image
except ImportError:
    Image = None

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("batch_process")

def setup_environment(args):
    """Set up environment variables and paths"""
    # Load .env file
    load_dotenv()

    # Set output directory env var before importing services
    if args.output_dir:
        os.environ["NOTE_OUTPUT_DIR"] = str(Path(args.output_dir).absolute())
        logger.info(f"Set NOTE_OUTPUT_DIR to {os.environ['NOTE_OUTPUT_DIR']}")
    
    # Set Image Base URL for local usage if not provided
    if "IMAGE_BASE_URL" not in os.environ:
        os.environ["IMAGE_BASE_URL"] = "screenshots"
        logger.info("Set IMAGE_BASE_URL to 'screenshots' for local relative paths")

    # Set API related env vars if provided
    if args.api_key:
        os.environ["OPENAI_API_KEY"] = args.api_key
    if args.base_url:
        os.environ["OPENAI_BASE_URL"] = args.base_url
    if args.model:
        os.environ["GPT_MODEL"] = args.model
    
    # Add current directory to sys.path to ensure imports work
    current_dir = Path(__file__).parent.absolute()
    if str(current_dir) not in sys.path:
        sys.path.insert(0, str(current_dir))

def mock_dependencies():
    """Mock database dependencies to avoid DB requirement"""
    # Create mock module
    mock_dao = MagicMock()
    
    def log_update(task_id, status, markdown=None):
        logger.info(f"Task {task_id} status update: {status}")
        return MagicMock()
        
    mock_dao.update_task_status = log_update
    mock_dao.create_task = MagicMock()
    mock_dao.get_task_by_id = MagicMock()
    
    # Inject into sys.modules
    sys.modules['app.db'] = MagicMock()
    sys.modules['app.db.video_task_dao'] = mock_dao
    logger.info("Mocked app.db.video_task_dao functions via sys.modules")

def process_videos(args):
    """Process videos in the input directory OR from URL"""
    from app.services.note import NoteGenerator
    
    video_files = []
    
    if args.input_url:
        video_files = [args.input_url]
        logger.info(f"Processing single URL: {args.input_url}")
    elif args.input_dir:
        input_dir = Path(args.input_dir)
        if not input_dir.exists():
            logger.error(f"Input directory not found: {input_dir}")
            return

        # Extensions to look for
        extensions = ['*.mp4', '*.mov', '*.mkv', '*.avi', '*.mp3', '*.wav']
        for ext in extensions:
            video_files.extend(list(input_dir.glob(ext)))
            # Also check lowercase/uppercase
            video_files.extend(list(input_dir.glob(ext.upper())))
        
        # Remove duplicates
        video_files = list(set(video_files))
        video_files.sort()
        
        if not video_files:
            logger.warning(f"No video files found in {input_dir}")
            return
            
        logger.info(f"Found {len(video_files)} files to process")
    else:
        logger.error("Must provide either --input-dir or --input-url")
        return
    
    # Prepare model config
    model_config = {}
    if args.provider:
        model_config['provider'] = args.provider
        model_config['provider_type'] = args.provider # Simple mapping for now
    if args.api_key:
        model_config['api_key'] = args.api_key
    if args.base_url:
        model_config['base_url'] = args.base_url
    if args.model:
        model_config['model'] = args.model
    if args.transcriber:
        model_config['transcriber'] = args.transcriber
        
    generator = NoteGenerator(model_config=model_config)
    
    for i, video_path in enumerate(video_files):
        try:
            # Handle Path objects vs URL strings
            if isinstance(video_path, Path):
                 filename = video_path.name
                 video_path_str = str(video_path)
            else:
                 # URL case
                 parsed = urllib.parse.urlparse(video_path)
                 filename = os.path.basename(parsed.path)
                 filename = urllib.parse.unquote(filename)
                 if not filename:
                     filename = "downloaded_video"
                 video_path_str = video_path

            logger.info(f"[{i+1}/{len(video_files)}] Processing {filename}...")
            
            # Generate a deterministic task_id based on filename to allow caching/re-runs
            filename_hash = hashlib.md5(filename.encode('utf-8')).hexdigest()
            task_id = filename_hash[:8]
            logger.info(f"Using deterministic task_id: {task_id} for {filename}")
            
            if args.input_markdown and i == 0:
                # Custom mode: use provided markdown
                logger.info(f"Using provided markdown from {args.input_markdown}")
                markdown_content = Path(args.input_markdown).read_text(encoding='utf-8')
                
                # Insert screenshots
                if args.screenshot:
                    markdown_content = generator.insert_screenshots(markdown_content, video_path_str, task_id)
                
                # Create a pseudo-result
                from app.models.notes_model import NoteResult
                result = NoteResult(
                    markdown=markdown_content,
                    transcript=None,
                    filename=filename
                )
            else:
                # Normal mode
                result = generator.generate(
                    video_path=video_path_str,
                    filename=filename,
                    task_id=task_id,
                    screenshot=args.screenshot,
                    note_style=args.style,
                    only_transcribe=args.only_transcribe
                )
            
            # Export to DOCX
            if args.only_transcribe:
                logger.info("Skipping DOCX export as --only-transcribe is enabled")
            elif Document is None:
                logger.warning("python-docx not installed, skipping DOCX export")
            else:
                try:
                    doc = Document()
                    
                    # Title
                    heading = doc.add_heading(filename.rsplit('.', 1)[0], 0)
                    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    
                    # Content
                    if result and result.markdown:
                        # Simple markdown to docx conversion
                        lines = result.markdown.split('\n')
                        for line in lines:
                            line = line.strip()
                            if not line:
                                continue
                                
                            if line.startswith('### '):
                                p = doc.add_heading(line[4:], level=2)
                            elif line.startswith('## '):
                                p = doc.add_heading(line[3:], level=1)
                            elif line.startswith('# '):
                                p = doc.add_heading(line[2:], level=0)
                            elif line.startswith('![]('):
                                # Image
                                try:
                                    img_url = line.split('(')[1].split(')')[0]
                                    if 'screenshots' in img_url:
                                        img_name = img_url.split('/')[-1]
                                        img_path = Path(os.environ["NOTE_OUTPUT_DIR"]) / "screenshots" / img_name
                                        img_path = img_path.resolve() # Ensure absolute path
                                        
                                        if img_path.exists():
                                            # Use PIL to sanitize the image for python-docx
                                            if Image:
                                                try:
                                                    with Image.open(img_path) as img:
                                                        img.save(img_path)
                                                except Exception as pil_e:
                                                    logger.debug(f"PIL sanitization failed: {pil_e}")

                                            doc.add_picture(str(img_path), width=Inches(6))
                                            last_paragraph = doc.paragraphs[-1] 
                                            last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                                        else:
                                             logger.warning(f"Image not found at path: {img_path}")
                                except Exception as e:
                                    logger.warning(f"Could not add image: {e.__class__.__name__}: {e}")
                            elif line.startswith('- ') or line.startswith('* '):
                                doc.add_paragraph(line[2:], style='List Bullet')
                        else:
                            doc.add_paragraph(line)

                    # Add Original Transcript as Appendix
                    if result.transcript and result.transcript.full_text:
                        doc.add_page_break()
                        doc.add_heading("附录：原始转录文本", level=1)
                        doc.add_paragraph(result.transcript.full_text)
                                
                    docx_path = Path(os.environ["NOTE_OUTPUT_DIR"]) / f"{filename.rsplit('.', 1)[0] or 'note'}.docx"
                    doc.save(docx_path)
                    logger.info(f"Exported DOCX: {docx_path}")
                    
                except Exception as e:
                    logger.error(f"DOCX export failed: {e}", exc_info=True)
            
            logger.info(f"Finished {filename}")
            
        except Exception as e:
            logger.error(f"Failed to process {video_path}: {e}", exc_info=True)

def main():
    parser = argparse.ArgumentParser(description="Batch process videos to notes")
    parser.add_argument("--input-dir", required=False, help="Directory containing video files")
    parser.add_argument("--input-url", required=False, help="Single Video URL to process")
    parser.add_argument("--output-dir", help="Directory to save notes and assets", default="note_results")
    parser.add_argument("--api-key", help="LLM API Key")
    parser.add_argument("--base-url", help="LLM Base URL")
    parser.add_argument("--model", help="Model name (e.g. gpt-4o, qwen-plus)")
    parser.add_argument("--provider", help="Provider name (openai, ollama, etc)", default="openai")
    parser.add_argument("--style", help="Note style (simple, detailed, academic, creative)", default="simple")
    parser.add_argument("--screenshot", action="store_true", help="Enable screenshots")
    
    parser.add_argument("--transcriber", help="Transcriber type (fast-whisper, dashscope, qwen)", default=None)
    parser.add_argument("--only-transcribe", action="store_true", help="Only transcribe, skip summarization (No LLM API key required)")
    parser.add_argument("--input-markdown", help="Path to markdown file to use for note generation (skips transcription/summarization)")
    
    args = parser.parse_args()
    
    setup_environment(args)
    mock_dependencies()
    process_videos(args)

if __name__ == "__main__":
    main()
