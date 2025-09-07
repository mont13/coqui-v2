#!/bin/bash

echo "🔧 Příprava TTS prostředí..."

# Funkce pro kontrolu běžících kontejnerů
check_running_containers() {
    echo "🔍 Kontroluji běžící TTS kontejnery..."
    
    # Kontrola kontejnerů na portu 5002
    RUNNING_ON_5002=$(docker ps --format "table {{.Names}}\t{{.Ports}}" | grep "5002" || true)
    if [ ! -z "$RUNNING_ON_5002" ]; then
        echo "⚠️  Nalezen běžící kontejner na portu 5002:"
        echo "$RUNNING_ON_5002"
        
        read -p "🛑 Chcete zastavit běžící TTS služby? (y/n): " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            echo "🛑 Zastavuji běžící TTS služby..."
            docker compose -f docker-compose-fixed.yml down --remove-orphans 2>/dev/null || true
            
            # Zastavení všech TTS kontejnerů
            TTS_CONTAINERS=$(docker ps -q --filter "ancestor=ghcr.io/coqui-ai/tts")
            if [ ! -z "$TTS_CONTAINERS" ]; then
                echo "🛑 Zastavuji TTS kontejnery..."
                docker stop $TTS_CONTAINERS
            fi
            
            echo "✅ Běžící služby zastaveny"
        else
            echo "⚠️  Pokračuji s běžícími službami - může dojít ke konfliktu portů!"
        fi
    else
        echo "✅ Žádné konflikty na portu 5002"
    fi
}

# Funkce pro kontrolu Docker Compose souboru
check_compose_file() {
    if [ -f "docker-compose-fixed.yml" ]; then
        echo "📄 Soubor docker-compose-fixed.yml už existuje"
        
        # Kontrola jestli obsahuje správnou verzi
        if grep -q "\- --model_name" docker-compose-fixed.yml; then
            echo "✅ Compose soubor obsahuje opravený downloader"
        else
            echo "⚠️  Compose soubor neobsahuje nejnovější opravu"
            read -p "🔄 Chcete aktualizovat na nejnovější verzi? (y/n): " -n 1 -r
            echo
            if [[ $REPLY =~ ^[Yy]$ ]]; then
                create_compose_file
            fi
        fi
    else
        echo "❌ Soubor docker-compose-fixed.yml neexistuje!"
        echo "Vytvářím..."
        create_compose_file
    fi
}

# Funkce pro vytvoření Compose souboru
create_compose_file() {
    cat > docker-compose-fixed.yml << 'EOF'
services:
  # Service pro stažení modelu
  tts-downloader:
    image: ghcr.io/coqui-ai/tts
    volumes:
      - tts_models:/root/.local/share/tts
    command:
      - --model_name
      - tts_models/multilingual/multi-dataset/xtts_v2
      - --text
      - "Inicializace modelu pro stažení"
      - --speaker_idx
      - "Ludvig Milivoj"
      - --language_idx
      - "cs"
      - --out_path
      - /tmp/init.wav
    profiles:
      - setup

  # Hlavní TTS server
  tts-server:
    image: ghcr.io/coqui-ai/tts
    ports:
      - "5002:5002"
    volumes:
      - tts_models:/root/.local/share/tts
      - ./audio_output:/app/output
    entrypoint: ["/bin/bash", "-c"]
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
    command:
      - |
        echo "🚀 Spouštím TTS server s XTTS v2..."
        echo "📁 Ověřuji cesty k modelu..."
        ls -la /root/.local/share/tts/tts_models--multilingual--multi-dataset--xtts_v2/
        echo "🔧 Spouštím server s explicitními cestami..."
        python3 -m TTS.server.server \
          --model_path /root/.local/share/tts/tts_models--multilingual--multi-dataset--xtts_v2 \
          --config_path /root/.local/share/tts/tts_models--multilingual--multi-dataset--xtts_v2/config.json \
          --use_cuda true \
          --port 5002
    environment:
      - NVIDIA_VISIBLE_DEVICES=all
    restart: unless-stopped

volumes:
  tts_models:
    driver: local
EOF
    echo "✅ Soubor docker-compose-fixed.yml vytvořen/aktualizován"
}

# Funkce pro kontrolu GPU
check_gpu() {
    echo "🎮 Kontroluji GPU dostupnost..."
    
    if command -v nvidia-smi &> /dev/null; then
        GPU_INFO=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null || echo "Nedostupné")
        if [ "$GPU_INFO" != "Nedostupné" ]; then
            echo "✅ GPU nalezeno: $GPU_INFO"
            
            # Kontrola Docker GPU podpory
            if docker run --rm --gpus all nvidia/cuda:11.0-base nvidia-smi &>/dev/null; then
                echo "✅ Docker GPU podpora funguje"
            else
                echo "⚠️  Docker GPU podpora není dostupná - TTS poběží na CPU"
            fi
        else
            echo "⚠️  GPU není dostupné - TTS poběží na CPU"
        fi
    else
        echo "⚠️  nvidia-smi není nainstalováno - TTS poběží na CPU"
    fi
}

# Funkce pro zobrazení stavu volume
check_volumes() {
    echo "📦 Kontroluji TTS volumes..."
    
    if docker volume ls | grep -q "tts_models"; then
        VOLUME_SIZE=$(docker system df -v | grep "tts_models" | awk '{print $3}' || echo "Neznámá")
        echo "✅ Volume 'tts_models' existuje (velikost: $VOLUME_SIZE)"
        
        # Kontrola jestli obsahuje model
        MODEL_CHECK=$(docker run --rm -v tts_models:/data alpine ls -la /data 2>/dev/null || echo "")
        if echo "$MODEL_CHECK" | grep -q "xtts_v2"; then
            echo "✅ Model XTTS v2 je už stažený - můžete rovnou spustit server"
        else
            echo "📥 Model XTTS v2 bude potřeba stáhnout"
        fi
    else
        echo "📦 Volume 'tts_models' bude vytvořen při prvním spuštění"
    fi
}

# Hlavní kontroly
echo "=================================================="
check_running_containers
echo ""
check_gpu  
echo ""
check_volumes
echo ""

# 1. Vytvoření struktury adresářů
echo "📁 Vytvářím adresáře..."
mkdir -p audio_output
mkdir -p scripts

# 2. Kontrola Docker Compose souboru
check_compose_file

# 3. Zobrazení struktury
echo "📁 Struktura adresářů:"
tree -L 2 . 2>/dev/null || ls -la

echo ""
echo "✅ Prostředí připraveno!"
echo "=================================================="
echo "🚀 Spusťte TTS server pomocí:"
echo ""
echo "   📥 1. Stažení modelu (pouze první krát):"
echo "      docker compose -f docker-compose-fixed.yml down --remove-orphans"
echo "      docker compose -f docker-compose-fixed.yml --profile setup run tts-downloader"
echo ""
echo "   🚀 2. Spuštění serveru:"
echo "      docker compose -f docker-compose-fixed.yml up tts-server"
echo ""
echo "   🛑 3. Zastavení serveru:"
echo "      docker compose -f docker-compose-fixed.yml down"
echo ""
echo "   📊 4. Stav služeb:"
echo "      docker compose -f docker-compose-fixed.yml ps"
