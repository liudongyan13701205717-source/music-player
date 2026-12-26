"""共享测试环境：在任何测试模块 import app 之前统一设置数据库路径。

core.database.DB_PATH 在首次 import 时从环境变量取值并固定，因此该设置
必须先于所有测试模块的模块级代码执行（conftest.py 保证这一点）。
各测试文件不要再自行 mkdtemp + 设置 MUSIC_DB_PATH（会产生 import 竞争）。
"""
import os
import tempfile

_test_dir = tempfile.mkdtemp(prefix="music_suite_test_")
os.environ["MUSIC_DB_PATH"] = os.path.join(_test_dir, "test.db")
