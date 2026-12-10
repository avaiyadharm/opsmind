# DNS Resolution and TLS Certificate Failures

## DNS
Errors such as `getaddrinfo ENOTFOUND`, `Temporary failure in name resolution` or `NXDOMAIN` indicate the resolver could not resolve a name. Check `/etc/resolv.conf`, the reachability of the configured nameservers, and whether a recent change removed a record. DNS failures often appear as sudden spikes of connection errors across many services at once.

## TLS
`certificate has expired`, `x509: certificate signed by unknown authority` and `SSL routines::certificate verify failed` indicate certificate problems. Check expiry with `openssl s_client -connect host:443 -servername host | openssl x509 -noout -dates`. Automate renewal and alert 14 days before expiry.
