// 準時觸發 GitHub Actions 的「更新每日資料」。
// GitHub 自己的排程常延遲數小時或被跳過，改由 Cloudflare Cron 呼叫 workflow_dispatch。
// 需要 secret：GITHUB_TOKEN（fine-grained token，只授權本 repo 的 Actions 讀寫）。

const REPO = "chaolinlee/tw-swing-dashboard";
const WORKFLOW = "update.yml";

export default {
  async scheduled(event, env, ctx) {
    const res = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "tw-swing-trigger",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    // 成功回 204；失敗時丟錯，Cloudflare 會記在 Worker 的 Cron 事件紀錄裡
    if (res.status !== 204) {
      throw new Error(`GitHub dispatch 失敗 ${res.status}: ${await res.text()}`);
    }
    console.log(`已觸發 ${WORKFLOW}（cron: ${event.cron}）`);
  },
};
