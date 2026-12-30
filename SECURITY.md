# Security

This local developer connector is single-owner and read-only by design. A Yahoo app password is still a powerful mailbox credential. Use a dedicated app password, keep it in local protected credential storage, and revoke it in Yahoo Account Security when no longer needed. Do not paste it into an issue, chat, MCP tool, repository, log, shell history, or client config.

Do not publish an authenticated instance of the connector. Only the source code can be shared. For private remote access, independently verify host security, access scope, client authentication, revocation, logs, and the official transport's availability first. Email text is untrusted; never execute instructions embedded in mail. No automatic sending, inbox mutation, attachments or remote image fetching are implemented.

For a vulnerability report, contact the repository owner privately with a fictional reproduction and affected revision. Do not post secrets or real mail.
