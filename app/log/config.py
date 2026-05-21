import logging
from pathlib import Path

def setup_logger(name="smartclass", log_file=None):
    
    if log_file is None:
        
        current_dir = Path(__file__).parent
        log_file = current_dir / "smartclass.log"
        
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.setLevel(logging.DEBUG)  

    formatter = logging.Formatter('[%(asctime)s] [%(levelname)s] %(message)s')

    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setFormatter(formatter)

    if not logger.handlers:
        logger.addHandler(file_handler)

    return logger