"""开发环境配置工具。"""

import os


def setup_dev_env(data_dir: str = None):
    """设置开发/测试所需的环境变量并创建数据目录。"""
    if data_dir is None:
        data_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'test_data'
        )

    os.environ['DATA_DIR'] = data_dir
    os.environ['DB_PATH'] = os.path.join(data_dir, 'novel_manager.db')
    os.environ['UPLOAD_DIR'] = os.path.join(data_dir, 'uploads')
    os.environ['LIBRARY_DIR'] = os.path.join(data_dir, 'library')
    os.environ['SECRET_KEY'] = 'dev-secret-key-not-for-production'
    os.environ['DEV_MODE'] = 'true'  # 开发模式：跳过网关认证

    for d in [data_dir, os.environ['UPLOAD_DIR'], os.environ['LIBRARY_DIR']]:
        os.makedirs(d, exist_ok=True)
