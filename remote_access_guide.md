# Guide d'Accès à Distance et Déploiement Production

Ce guide explique comment rendre votre instance **RenTEC AMI** accessible à distance pour vos opérateurs et administrateurs, tout en garantissant un niveau de sécurité industriel.

## 1. Configuration Réseau (Accès Public)

Pour accéder à RenTEC depuis l'extérieur (via Internet), vous devez :

1. **IP Publique Statistique** : S'assurer que le serveur dispose d'une IP publique fixe.
2. **Port Forwarding** : Sur votre routeur ou pare-feu (Firewall), rediriger le trafic entrant :
   - Port **8443 (HTTPS)** -> IP Locale du Serveur:8443
   - Port **1883 (MQTT)** -> IP Locale du Serveur:1883 (si vous avez des DCU sur le terrain via Internet GPRS).

---

## 2. Nom de Domaine et SSL (Certificat Réel)

Actuellement, RenTEC utilise des certificats auto-signés (`localhost.crt`). En production, vous devez utiliser un certificat valide (ex: Let's Encrypt).

### Étapes pour SSL Production :
1. Enregistrer un domaine (ex: `hes.rentec-niger.com`).
2. Mettre à jour `nginx.conf` pour pointer vers le nouveau nom de domaine.
3. Utiliser **Certbot** pour générer les certificats :
```bash
docker run -it --rm --name certbot \
  -v "/etc/letsencrypt:/etc/letsencrypt" \
  -v "/var/lib/letsencrypt:/var/lib/letsencrypt" \
  certbot/certbot certonly --standalone -d hes.rentec-niger.com
```

---

## 3. Accès Sécurisé par VPN (Recommandé)

Pour une sécurité maximale (National-Grade), il est recommandé de **ne pas** ouvrir RenTEC sur l'Internet public.

### Stratégie VPN :
- Installer un serveur VPN (ex: **OpenVPN** ou **WireGuard**) sur le même réseau que RenTEC.
- Les opérateurs doivent d'abord se connecter au VPN.
- Une fois connectés, ils accèdent à RenTEC via son IP locale (ex: `https://192.168.1.100:8443`).

---

## 4. Accès Mobile Money IPN (Inbound)

Pour que les opérateurs de paiement (Orange, Airtel) puissent notifier RenTEC des paiements (Webhooks), le port **443** (ou 8443) doit être ouvert spécifiquement pour leurs adresses IP (Whitelisting).

---

## 5. Monitoring de l'Infrastructure à Distance

- **Logs** : Vous pouvez consulter les logs à distance via Docker :
  `ssh user@server "docker logs -f rentec_app"`
- **InfluxDB Dashboard** : Accessible sur le port `8086` (doit être protégé par mot de passe robuste ou VPN).
- **Redis Stats** : Utilisez un outil comme `RedisInsight` via le tunnel VPN.

---

*En suivant ces recommandations, votre plateforme RenTEC AMI sera à la fois accessible pour vos équipes mobiles et protégée contre les intrusions extérieures.*
