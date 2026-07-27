// eslint.config.mjs —— 前端脚本（static/js）最小可行静态检查配置（ESLint 9 flat config）。
//
// 目的：为 novel-manager/app/server/static/js 下的浏览器脚本引入一道轻量、可回归的静态
// 检查，优先覆盖承载上传交互的 static/js/pages/upload.js，捕获「未定义变量 / 语法错误 /
// 不可达代码」等真实缺陷。它仅用于开发 / CI，不参与 FPK 运行时打包（见 package.json）。
//
// 规则基线：ESLint 官方 recommended（js.configs.recommended）。因这些脚本是以 IIFE 形式
// 直接在浏览器加载的传统脚本（sourceType: "script"，非 ES module），且惯用「try/catch 静默
// 失败」的空绑定，故仅把 no-unused-vars 的 caughtErrors 放宽为 "none"，其余保持 recommended：
// 既不对既有写法误报，又能拦住新引入的问题（ratchet 思路，与 Python 侧 ruff 门禁一致）。
import js from '@eslint/js';
import globals from 'globals';

export default [
  // node_modules 为依赖安装产物，不纳入检查。
  { ignores: ['node_modules/**'] },
  {
    files: ['static/js/**/*.js'],
    languageOptions: {
      ecmaVersion: 2021,
      sourceType: 'script',
      globals: { ...globals.browser },
    },
    rules: {
      ...js.configs.recommended.rules,
      'no-unused-vars': ['error', { caughtErrors: 'none' }],
    },
  },
];
