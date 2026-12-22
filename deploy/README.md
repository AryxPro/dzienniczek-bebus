# Wdrożenie lokalne (Debian + Docker + nginx + HTTPS)

Aplikacja działa w kontenerze Docker nasłuchującym **wyłącznie** na `127.0.0.1:8100`. Dostęp z telefonu (LAN / WireGuard) realizuje `nginx` przez HTTPS na porcie `8443`, z certyfikatem podpisanym przez lokalne CA (`mkcert`).

## 1. Certyfikat HTTPS (`mkcert`)

Na serwerze Debian:

```bash
sudo apt update && sudo apt install -y libnss3-tools curl
curl -JLO "https://dl.filippo.io/mkcert/latest?for=linux/amd64"
chmod +x mkcert-v*-linux-amd64
sudo mv mkcert-v*-linux-amd64 /usr/local/bin/mkcert

mkcert -install
mkdir -p /etc/nginx/certs
mkcert -cert-file /etc/nginx/certs/dzienniczek-bebus.pem \
       -key-file  /etc/nginx/certs/dzienniczek-bebus-key.pem \
       <LAN_IP> <WIREGUARD_IP> localhost 127.0.0.1
```

Ścieżkę do pliku `rootCA.pem` pokaże polecenie:

```bash
mkcert -CAROOT
```

Plik `rootCA.pem` (wyłącznie certyfikat publiczny, **nigdy** `rootCA-key.pem`!) skopiuj bezpiecznie na telefon z Androidem.

## 2. Konfiguracja `nginx`

```bash
sudo apt install -y nginx
sudo cp deploy/nginx.conf.example /etc/nginx/sites-available/dzienniczek-bebus
```

W pliku `/etc/nginx/sites-available/dzienniczek-bebus` uzupełnij placeholdery:
- `<SERVER_IP>` — np. `192.168.1.50` (lub lista IP rozdzielona spacją)
- `<PATH_TO_CERT_PEM>` — `/etc/nginx/certs/dzienniczek-bebus.pem`
- `<PATH_TO_KEY_PEM>` — `/etc/nginx/certs/dzienniczek-bebus-key.pem`

Włącz konfigurację i przeładuj `nginx`:

```bash
sudo ln -s /etc/nginx/sites-available/dzienniczek-bebus /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

## 3. Zapora sieciowa (`ufw`)

Zezwól na port `8443/tcp` **tylko** z sieci lokalnej (LAN) lub interfejsu WireGuard — nie wystawiaj aplikacji do publicznego internetu:

```bash
sudo ufw allow from 192.168.0.0/16 to any port 8443 proto tcp
# Opcjonalnie dla WireGuard (dostosuj podsieć i nazwę interfejsu):
sudo ufw allow in on wg0 to any port 8443 proto tcp
sudo ufw status verbose
```

Port `8100` pozostaje zbindowany do `127.0.0.1` i nie wymaga żadnej reguły w `ufw`.

## 4. Instalacja certyfikatu CA na Androidzie (wymagane dla PWA)

1. Prześlij plik `rootCA.pem` na telefon.
2. Otwórz: **Ustawienia → Bezpieczeństwo i prywatność → Więcej ustawień bezpieczeństwa → Szyfrowanie i dane uwierzytelniające → Zainstaluj certyfikat → Certyfikat urzędu certyfikacji (CA)**.
3. Zatwierdź ostrzeżenie i wskaż plik `rootCA.pem`.
4. Otwórz w Chrome adres `https://<SERVER_IP>:8443`. Połączenie powinno być oznaczone jako bezpieczne, a przeglądarka pozwoli dodać aplikację do ekranu głównego jako PWA.

## 5. Uruchomienie kontenera

```bash
cp .env.example .env
# uzupełnij wartości w .env
mkdir -p data
docker compose up -d --build
```
