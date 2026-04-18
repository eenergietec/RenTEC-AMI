#!/bin/bash

# Configuration
BACKUP_DIR="./backups"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
RETENTION_DAYS=7

# Charger les variables d'environnement
if [ -f .env ]; then
    export $(cat .env | xargs)
fi

mkdir -p $BACKUP_DIR

echo "[$(date)] Démarrage de la sauvegarde RenTEC..."

# 1. Sauvegarde PostgreSQL
echo "Sauvegarde PostgreSQL en cours..."
docker exec rentec_db_prod pg_dump -U $POSTGRES_USER $POSTGRES_DB > $BACKUP_DIR/db_backup_$TIMESTAMP.sql

# 2. Sauvegarde InfluxDB
echo "Sauvegarde InfluxDB en cours..."
docker exec rentec_influx_prod influx backup /tmp/influx_backup_$TIMESTAMP -t $INFLUXDB_TOKEN
docker cp rentec_influx_prod:/tmp/influx_backup_$TIMESTAMP $BACKUP_DIR/influx_$TIMESTAMP
docker exec rentec_influx_prod rm -rf /tmp/influx_backup_$TIMESTAMP

# 3. Compression
echo "Compression des archives..."
tar -czvf $BACKUP_DIR/rentec_full_backup_$TIMESTAMP.tar.gz $BACKUP_DIR/db_backup_$TIMESTAMP.sql $BACKUP_DIR/influx_$TIMESTAMP
rm $BACKUP_DIR/db_backup_$TIMESTAMP.sql
rm -rf $BACKUP_DIR/influx_$TIMESTAMP

# 4. Nettoyage des anciennes sauvegardes
find $BACKUP_DIR -type f -name "*.tar.gz" -mtime +$RETENTION_DAYS -delete

echo "[$(date)] Sauvegarde terminée : $BACKUP_DIR/rentec_full_backup_$TIMESTAMP.tar.gz"

# NOTE INDUSTRIELLE : Pour envoyer vers un stockage externe (Amazon S3), 
# décommentez la ligne suivante après avoir installé AWS CLI :
# aws s3 cp $BACKUP_DIR/rentec_full_backup_$TIMESTAMP.tar.gz s3://votre-bucket-backups/
