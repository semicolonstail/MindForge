# Security Policy

Please do not open public issues containing credentials, cookies, raw exports, private notes, or personal health data.

If you find a security issue, create a private report if the GitHub repository has private vulnerability reporting enabled. Otherwise, contact the maintainer privately before posting details in public.

## Local Secrets

MindForge expects secrets to live in `.env` or browser cookies. The repository should never include:

- Feishu/Lark app secrets or chat IDs
- Telegram bot tokens or channel IDs
- WeRead cookies such as `wr_skey`
- API keys
- raw Telegram exports
- generated notes containing personal journal content
