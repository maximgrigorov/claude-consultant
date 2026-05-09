"""Tests for the sanitization pipeline."""

from __future__ import annotations

import pytest
from claude_consultant.sanitizer import Sanitizer


@pytest.fixture()
def san() -> Sanitizer:
    return Sanitizer()


# ------------------------------------------------------------------ #
# IPv4                                                                #
# ------------------------------------------------------------------ #

class TestIPv4:
    def test_basic_ipv4_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("interface has IP 10.0.0.1 assigned")
        assert "10.0.0.1" not in text
        assert any(s.pattern_type == "IPv4_ADDR" for s in subs)

    def test_multiple_ipv4(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("src=192.168.1.5 dst=172.16.0.1")
        assert "192.168.1.5" not in text
        assert "172.16.0.1" not in text
        assert sum(1 for s in subs if s.pattern_type == "IPv4_ADDR") == 2

    def test_rfc1918_example_preserved(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("use range 192.168.x.x/24 for clients")
        assert "192.168.x.x" in text
        assert not any(s.pattern_type == "IPv4_ADDR" for s in subs)

    def test_cidr_notation_ip_sanitized(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("network 10.10.10.0/24")
        assert "10.10.10.0" not in text
        assert "/24" in text

    def test_loopback_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("listening on 127.0.0.1:80")
        assert "127.0.0.1" not in text

    def test_broadcast_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("broadcast 255.255.255.0")
        assert "255.255.255.0" not in text

    def test_substitution_position(self, san: Sanitizer) -> None:
        original = "IP: 1.2.3.4 end"
        text, subs = san.sanitize(original)
        assert len(subs) == 1
        assert subs[0].start == original.index("1.2.3.4")
        assert subs[0].end == subs[0].start + len("1.2.3.4")


# ------------------------------------------------------------------ #
# IPv6                                                                #
# ------------------------------------------------------------------ #

class TestIPv6:
    def test_full_ipv6_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("addr 2001:0db8:85a3:0000:0000:8a2e:0370:7334")
        assert "2001:0db8" not in text
        assert any(s.pattern_type == "IPv6_ADDR" for s in subs)

    def test_compressed_ipv6_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("IPv6: fe80::1")
        assert "fe80::1" not in text

    def test_loopback_ipv6_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("loopback ::1 is fine")
        assert "::1" not in text


# ------------------------------------------------------------------ #
# MAC addresses                                                       #
# ------------------------------------------------------------------ #

class TestMAC:
    def test_colon_mac_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("ether1: mac=aa:bb:cc:dd:ee:ff")
        assert "aa:bb:cc:dd:ee:ff" not in text
        assert any(s.pattern_type == "MAC_ADDR" for s in subs)

    def test_hyphen_mac_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("MAC: AA-BB-CC-DD-EE-FF")
        assert "AA-BB-CC-DD-EE-FF" not in text

    def test_uppercase_mac_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("link/ether 00:1A:2B:3C:4D:5E")
        assert "00:1A:2B:3C:4D:5E" not in text


# ------------------------------------------------------------------ #
# Passwords                                                           #
# ------------------------------------------------------------------ #

class TestPasswords:
    def test_password_equals(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("password=s3cr3tP@ss!")
        assert "s3cr3tP@ss!" not in text
        assert any(s.pattern_type == "PASSWORD" for s in subs)

    def test_passwd_colon(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("passwd: hunter2")
        assert "hunter2" not in text

    def test_pwd_equals(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("pwd=mysecret")
        assert "mysecret" not in text

    def test_case_insensitive(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("PASSWORD=UpperCasePass")
        assert "UpperCasePass" not in text

    def test_psk_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("psk=MyPreSharedKey123")
        assert "MyPreSharedKey123" not in text
        assert any(s.pattern_type == "PASSWORD" for s in subs)

    def test_passphrase_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("passphrase: correct horse battery staple")
        assert "correct" not in text


# ------------------------------------------------------------------ #
# API tokens / Bearer                                                 #
# ------------------------------------------------------------------ #

class TestAPITokens:
    def test_bearer_token(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc")
        assert "eyJhbGciOiJIUzI1NiJ9" not in text
        assert any(s.pattern_type == "API_TOKEN" for s in subs)

    def test_api_key_assignment(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("api_key=sk-1234567890abcdef")
        assert "sk-1234567890abcdef" not in text

    def test_token_equals(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("token=abc123xyz789")
        assert "abc123xyz789" not in text

    def test_client_secret_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("client_secret=my-oauth-secret-value")
        assert "my-oauth-secret-value" not in text


# ------------------------------------------------------------------ #
# WireGuard keys                                                      #
# ------------------------------------------------------------------ #

class TestWireGuardKeys:
    WG_KEY = "YFAnE0psgIdiAF7XR4abxiwVRnlMfgBmEAMuMl+YGTA="

    def test_wg_private_key_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize(f"PrivateKey = {self.WG_KEY}")
        assert self.WG_KEY not in text
        assert any(s.pattern_type == "WG_KEY" for s in subs)

    def test_wg_public_key_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize(f"PublicKey = {self.WG_KEY}")
        assert self.WG_KEY not in text

    def test_short_base64_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("data=YFAnE0psgIdiAF7XR4abxiwVRnlMfgBmEAMuMl+YGT")
        assert not any(s.pattern_type == "WG_KEY" for s in subs)


# ------------------------------------------------------------------ #
# SSH private key blocks                                              #
# ------------------------------------------------------------------ #

class TestSSHPrivateKey:
    RSA_BLOCK = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEA0Z3VS5JJcds3xHn/ygWep4m4\n"
        "-----END RSA PRIVATE KEY-----"
    )
    OPENSSH_BLOCK = (
        "-----BEGIN OPENSSH PRIVATE KEY-----\n"
        "b3BlbnNzaC1rZXktdjEAAAAA\n"
        "-----END OPENSSH PRIVATE KEY-----"
    )

    def test_rsa_block_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize(self.RSA_BLOCK)
        assert "MIIEowIBAAKCAQEA" not in text
        assert any(s.pattern_type == "SSH_PRIVATE_KEY" for s in subs)

    def test_openssh_block_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize(self.OPENSSH_BLOCK)
        assert "b3BlbnNzaC1rZXktdjEAAAAA" not in text

    def test_public_key_not_replaced(self, san: Sanitizer) -> None:
        pubkey = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC user@host"
        text, subs = san.sanitize(pubkey)
        assert not any(s.pattern_type == "SSH_PRIVATE_KEY" for s in subs)


# ------------------------------------------------------------------ #
# Secret paths                                                        #
# ------------------------------------------------------------------ #

class TestSecretPaths:
    def test_etc_ssl_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("cert file /etc/ssl/certs/server.pem not found")
        assert "/etc/ssl/certs/server.pem" not in text
        assert any(s.pattern_type == "SECRET_PATH" for s in subs)

    def test_etc_wireguard_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("include /etc/wireguard/wg0.conf")
        assert "/etc/wireguard/wg0.conf" not in text

    def test_etc_ssh_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("key: /etc/ssh/id_rsa")
        assert "/etc/ssh/id_rsa" not in text

    def test_plain_etc_path_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("config is at /etc/nginx/nginx.conf")
        assert not any(s.pattern_type == "SECRET_PATH" for s in subs)


# ------------------------------------------------------------------ #
# Hostnames                                                           #
# ------------------------------------------------------------------ #

class TestHostnames:
    def test_fqdn_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("connecting to router.corp.example.com")
        assert "router.corp.example.com" not in text
        assert any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_two_label_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("host.local is not a FQDN")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_version_number_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("version 7.4.1 is installed")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_numeric_only_labels_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("host is 10.20.30 — invalid IP")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_file_extension_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("edit config.yaml.example")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_yaml_filename_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("see cli-config.yaml.example for reference")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_service_file_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("check claude-consultant.service.example")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)

    def test_dotted_path_with_extension_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("edit settings.local.json")
        assert not any(s.pattern_type == "HOSTNAME" for s in subs)


# ------------------------------------------------------------------ #
# New patterns: Email, Connection strings, JWT, Home paths, Hex       #
# ------------------------------------------------------------------ #

class TestEmail:
    def test_email_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("contact admin@example.com for access")
        assert "admin@example.com" not in text
        assert any(s.pattern_type == "EMAIL" for s in subs)

    def test_multiple_emails(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("from user@corp.org to root@server.net")
        assert "user@corp.org" not in text
        assert "root@server.net" not in text


class TestConnectionString:
    def test_postgres_url_replaced(self, san: Sanitizer) -> None:
        url = "postgres://admin:s3cret@db.internal.corp:5432/prod"
        text, subs = san.sanitize(url)
        assert "s3cret" not in text
        assert any(s.pattern_type == "CONNECTION_STRING" for s in subs)

    def test_redis_url_replaced(self, san: Sanitizer) -> None:
        url = "redis://default:mypassword@redis.local:6379/0"
        text, subs = san.sanitize(url)
        assert "mypassword" not in text

    def test_jdbc_url_replaced(self, san: Sanitizer) -> None:
        url = "jdbc:oracle:thin:@dbhost:1521:ORCL"
        text, subs = san.sanitize(url)
        assert "dbhost" not in text


class TestJWT:
    JWT_SAMPLE = (
        "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9"
        ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
        ".SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    )

    def test_jwt_standalone_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize(f"header {self.JWT_SAMPLE} end")
        assert self.JWT_SAMPLE not in text
        assert any(s.pattern_type == "JWT" for s in subs)

    def test_jwt_in_token_assignment_still_sanitized(self, san: Sanitizer) -> None:
        text, subs = san.sanitize(f"token: {self.JWT_SAMPLE}")
        assert self.JWT_SAMPLE not in text


class TestHomePath:
    def test_home_path_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("logs at /home/mgrigorov/claude-consultant/logs")
        assert "mgrigorov" not in text
        assert any(s.pattern_type == "HOME_PATH" for s in subs)

    def test_home_path_bare_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("user home is /home/deploy")
        assert "deploy" not in text


class TestHexSecret:
    def test_sha256_hash_replaced(self, san: Sanitizer) -> None:
        h = "a" * 64
        text, subs = san.sanitize(f"digest: {h}")
        assert h not in text
        assert any(s.pattern_type == "HEX_SECRET" for s in subs)

    def test_short_hex_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("color: #ff00ff")
        assert not any(s.pattern_type == "HEX_SECRET" for s in subs)

    def test_all_zeros_not_replaced(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("mask: " + "0" * 64)
        assert not any(s.pattern_type == "HEX_SECRET" for s in subs)


# ------------------------------------------------------------------ #
# Preserved patterns (must NOT be sanitized)                         #
# ------------------------------------------------------------------ #

class TestPreserved:
    def test_vlan_id_preserved(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("set vlan-id=100")
        assert "vlan-id=100" in text

    def test_port_number_preserved(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("listen on port 8080")
        assert "8080" in text

    def test_protocol_name_preserved(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("protocol BGP session")
        assert "BGP" in text

    def test_cidr_subnet_mask_preserved(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("subnet mask /24 applies here")
        assert "/24" in text

    def test_error_message_preserved(self, san: Sanitizer) -> None:
        msg = "Error: connection timed out after 30s"
        text, subs = san.sanitize(msg)
        assert "connection timed out" in text

    def test_routeros_command_structure_preserved(self, san: Sanitizer) -> None:
        cmd = "/ip route add dst-address=0.0.0.0/0 gateway=10.x.x.1"
        text, subs = san.sanitize(cmd)
        assert "/ip route add" in text
        assert "dst-address=" in text
        assert "/0" in text
        assert "gateway=" in text
        assert "10.x.x.1" in text


# ------------------------------------------------------------------ #
# Reversibility                                                       #
# ------------------------------------------------------------------ #

class TestReversibility:
    def test_restore_single_ip(self, san: Sanitizer) -> None:
        original = "host 192.168.1.1 unreachable"
        sanitized, subs = san.sanitize(original)
        restored = san.restore(sanitized, subs)
        assert restored == original

    def test_restore_multiple_types(self, san: Sanitizer) -> None:
        original = (
            "password=abc123 and host 10.0.0.1 with mac 00:11:22:33:44:55"
        )
        sanitized, subs = san.sanitize(original)
        restored = san.restore(sanitized, subs)
        assert restored == original

    def test_tokens_are_unique(self, san: Sanitizer) -> None:
        text = "ip1=1.2.3.4 ip2=5.6.7.8 ip3=9.10.11.12"
        _, subs = san.sanitize(text)
        tokens = [s.token for s in subs]
        assert len(tokens) == len(set(tokens)), "tokens must be unique"


# ------------------------------------------------------------------ #
# Edge cases                                                          #
# ------------------------------------------------------------------ #

class TestEdgeCases:
    def test_empty_string(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("")
        assert text == ""
        assert subs == []

    def test_no_sensitive_data(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("set interface ether1 mtu 1500")
        assert subs == []

    def test_overlapping_patterns_no_double_replace(self, san: Sanitizer) -> None:
        text, subs = san.sanitize("password=10.0.0.1")
        assert len(subs) >= 1
        assert "10.0.0.1" not in text or "password" not in text.lower()

    def test_multiple_sanitizations_independent(self, san: Sanitizer) -> None:
        san2 = Sanitizer()
        t1, s1 = san.sanitize("ip 1.2.3.4")
        t2, s2 = san2.sanitize("ip 1.2.3.4")
        assert t1 == t2
        assert s1[0].token == s2[0].token
