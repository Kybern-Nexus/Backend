# EC2 deployment trust anchor

`ec2-host-key.pub` must contain the shared integration EC2 server's ED25519
**public host key**, obtained using an existing trusted console or SSH session:

```sh
cat /etc/ssh/ssh_host_ed25519_key.pub
```

This is not the engineer's SSH private key. Do not copy any file lacking `.pub`.
The deployment workflow constructs a private known_hosts file from this reviewed
public key and uses StrictHostKeyChecking=yes. A changed/missing key fails closed.
Host rotation requires confirming and reviewing the replacement public key; do
not use ssh-keyscan over an unverified connection as an authenticity check.

The expected host key was supplied by the owner from their trusted EC2 terminal
on 25 November 2026. Only its public key material is versioned; the host's private
address/comment is replaced with the deployment alias.
