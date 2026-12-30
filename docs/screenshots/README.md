# Console screenshot checklist

Capture the actual running console in a normal browser window at http://localhost:5174,
rather than capturing VS Code, terminals or secret-bearing configuration tabs.
Use non-sensitive sample prompts and request data, and review the image for local
paths, credentials or personal information before publishing.

Recommended screenshot filenames:

| Page | Filename |
| --- | --- |
| Overview | `overview.png` |
| LLM Playground | `playground.png` |
| Providers | `providers.png` |
| Live Monitoring | `monitoring.png` |
| Request Logs | `request-logs.png` |
| Cost & Usage | `cost-usage.png` |
| Settings | `settings.png` |
| Light theme example | `overview-light.png` |

Save the screenshots in this folder. Once a real image exists, add a Markdown
image reference to the project README, for example:

```markdown
![NexusLLM Overview](docs/screenshots/overview.png)
```

Do not add links to screenshots before the files exist. This package contains
documentation and example environment templates, not fabricated screenshots.
