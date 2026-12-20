'use strict';
const vscode = require('vscode');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const path = require('node:path');
const run = promisify(execFile);

function activate(context) {
  const events = new vscode.EventEmitter();
  let groups = [], all = [], pending;
  const view = vscode.window.createTreeView('membridge.projects', {
    showCollapseAll: true,
    treeDataProvider: {
      onDidChangeTreeData: events.event,
      getTreeItem: node => node,
      getChildren: parent => parent ? parent.children : groups
    }
  });
  function groupNode(group) {
    const node = new vscode.TreeItem(group.label, vscode.TreeItemCollapsibleState.Collapsed);
    node.id = group.key;
    node.iconPath = new vscode.ThemeIcon(group.pinned ? 'pinned' : 'folder');
    node.description = String(group.items.length);
    node.tooltip = group.label + ' · ' + group.key.slice(0, 5);
    node.children = group.items.map(item => {
      const leaf = new vscode.TreeItem(item.title);
      leaf.id = group.key + '/' + item.id;
      leaf.description = item.source;
      leaf.iconPath = new vscode.ThemeIcon(item.star ? 'star-full' : 'comment');
      leaf.tooltip = [item.title, item.source, new Date(item.updated).toLocaleString(), ...item.tags]
        .join('\n');
      leaf.command = {command: 'membridge.copy', title: '复制会话引用', arguments: [leaf.id]};
      all.push({label:item.title, description:item.source, detail:[group.label,...item.tags].join(' · '),
        id:leaf.id, uid:item.id, read:group.read});
      return leaf;
    });
    return node;
  }
  async function load() {
    view.message = '正在读取项目…';
    try {
      const {python} = require('./local.json');
      const {stdout} = await run(python, ['-I', '-B', path.join(__dirname, 'index.py')],
        {cwd: __dirname, maxBuffer: 16*1024*1024, timeout:45000, windowsHide:true});
      const data = JSON.parse(stdout);
      all = [];
      groups = data.groups.map(groupNode);
      view.message = !groups.length ? '暂无已授权项目' :
        data.warnings ? data.warnings + ' 个项目未完整读取' : undefined;
    } catch {
      groups = []; all = [];
      view.message = '无法读取索引，请检查本机 Python 和项目权限后刷新。';
    }
    events.fire(undefined);
  }
  function refresh() {
    if (!pending) pending = load().finally(() => { pending = undefined; });
    return pending;
  }
  async function copy(id) {
    const item = all.find(x => x.id === id);
    if (!item) return;
    const prompt = '请用 MemBridge 在当前项目中查找会话 ' + item.uid +
      (item.read ? '，按授权读取末尾几条消息，概括进度并等我确认。' : '，只核对来源和标题。') +
      ' 若项目不匹配请停止。';
    await vscode.env.clipboard.writeText(prompt);
    vscode.window.setStatusBarMessage('已复制会话引用，可粘贴到同一项目的 AI 对话', 4500);
  }
  context.subscriptions.push(events, view,
    vscode.commands.registerCommand('membridge.copy', copy),
    vscode.commands.registerCommand('membridge.refresh', refresh),
    vscode.commands.registerCommand('membridge.find', async () => {
      await refresh();
      const choice = await vscode.window.showQuickPick(all, {
        matchOnDescription:true, matchOnDetail:true, placeHolder:'搜索项目、来源、标题或标签，回车复制引用'
      });
      if (choice) await copy(choice.id);
    }));
  return refresh();
}
module.exports = {activate};
