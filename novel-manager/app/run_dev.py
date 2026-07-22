"""启动脚本：在 Windows 上运行 Flask 开发服务器"""
import os
import sys

# 设置测试环境变量
from server.dev_config import setup_dev_env
setup_dev_env()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from server.app import create_app

app = create_app()

if __name__ == '__main__':
    print('🚀 启动开发服务器: http://127.0.0.1:5000')
    app.run(host='127.0.0.1', port=5000, debug=True)
