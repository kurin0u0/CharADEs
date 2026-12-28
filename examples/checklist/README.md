# 试用清单

这是 CharADEs 的 React/Vite 验收项目。勾选一项后在“待办”和“已完成”间切换，观察进度环和列表。用于验证口述改动后的按钮行为和热更新时的 React state。

按工具说明准备依赖后，双击 [React.command](../../tools/charades-lab/React.command) 并选择 App.jsx 和 style.css。试试说“在标题旁显示剩余待办数，全部完成后显示绿色对勾”。批准后勾选一项，再口述“把剩余数量换成橙色”。核对两次的卡片、进度和累计 Diff。

深蓝色按钮作用于全部四项，和当前筛选无关。可以在“已完成”没有内容时点“全部完成”，四项会同时出现。再点“全部重置”，筛选保持不变，进度归零。

使用[工具的固定运行器](../../tools/charades-lab/README.md)做回归，无需在本目录安装依赖。若单独开发该示例，可在本目录使用 Node.js 24 运行 `npm install --ignore-scripts` 和 `npm run dev`，此时不涉及口述或 Git 任务。请在副本中单独开发，避免把安装产物带入验收。
