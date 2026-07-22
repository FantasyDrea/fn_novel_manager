"""测试脚本：验证 Flask 应用能否正常创建"""
import os
import sys

# 设置测试环境变量
from server.dev_config import setup_dev_env
setup_dev_env()

# 添加 server 包到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from server.app import create_app
    app = create_app()
    print('✅ Flask 应用创建成功!')
    print()
    print('注册的路由:')
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
        if 'static' not in rule.rule:
            methods = sorted(rule.methods - {'OPTIONS', 'HEAD'})
            print(f'  {rule.rule:40s}  [{",".join(methods)}]')
    print()
    print(f'总路由数: {len(list(app.url_map.iter_rules()))}')
    print('✅ 所有模块导入正常!')
except Exception as e:
    print(f'❌ 启动失败: {e}')
    import traceback
    traceback.print_exc()
    sys.exit(1)
