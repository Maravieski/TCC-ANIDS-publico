#!/usr/bin/env bash
# gravar.sh: F7, prepara a gravação do vídeo (OBS + deck em tela cheia, notificações pausadas)
#
# Uso: ./gravar.sh
# - pausa os avisos do GNOME enquanto o script roda e restaura ao sair;
# - abre o deck.html em modo quiosque (tela cheia, sem barra), num perfil de navegador separado;
# - depois abre o OBS (Flatpak) no perfil e na cena "Video TCC"; no diálogo do GNOME, escolher a JANELA do deck.
# Fechar o OBS encerra tudo (o deck fecha junto). Os vídeos vão para ~/Videos/video-tcc.
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"

banners="$(gsettings get org.gnome.desktop.notifications show-banners)"
gsettings set org.gnome.desktop.notifications show-banners false
trap 'gsettings set org.gnome.desktop.notifications show-banners "$banners"; echo "Avisos do GNOME restaurados."' EXIT

mkdir -p "$HOME/Videos/video-tcc"

# o deck abre antes do OBS, para a janela dele já aparecer no diálogo de compartilhamento
thorium-browser --user-data-dir="$HOME/.cache/deck-video-tcc" --no-first-run \
  --kiosk --start-fullscreen "file://$DIR/deck.html#s=1&k=0" >/dev/null 2>&1 &
deck_pid=$!

sleep 3
flatpak run --user com.obsproject.Studio \
  --profile "Video TCC" --collection "Video TCC" --scene "Gravação" >/dev/null 2>&1

echo "OBS fechado."
kill "$deck_pid" 2>/dev/null
wait "$deck_pid" 2>/dev/null
