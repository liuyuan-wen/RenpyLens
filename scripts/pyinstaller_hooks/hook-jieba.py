"""The overlay uses Tokenizer; its HMM probabilities are Python modules."""
from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files('jieba', includes=['dict.txt'])
