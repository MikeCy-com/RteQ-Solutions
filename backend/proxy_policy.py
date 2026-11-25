"""Accept forwarded headers only from explicitly configured proxy IPs."""
from ipaddress import ip_address
import os


def trusted_proxy_ips(raw):
    values=raw.split(',')
    if not 1<=len(values)<=8:
        raise ValueError('Configure one to eight exact reverse proxy IP addresses.')
    result=[]
    for value in values:
        value=value.strip()
        try:
            address=ip_address(value)
        except ValueError as exc:
            raise ValueError('Forwarded-header trust requires exact IP addresses, not networks or wildcards.') from exc
        if address.is_unspecified or address.is_multicast or '%' in value:
            raise ValueError('Invalid reverse proxy address.')
        # Uvicorn 0.25 uses exact peer-address strings; no CIDR assumptions.
        result.append(str(address))
    return ','.join(dict.fromkeys(result))


def main():
    import uvicorn
    allowed=trusted_proxy_ips(os.environ.get('RTEQ_TRUSTED_PROXY_IPS','127.0.0.1'))
    uvicorn.run('server:app',host='0.0.0.0',port=8000,
                proxy_headers=True,forwarded_allow_ips=allowed)


if __name__=='__main__':
    main()
