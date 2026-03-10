#!/bin/bash

# Install deno (required by yt-dlp for YouTube JS challenge solving)
if ! command -v deno &> /dev/null; then
    echo "📥 Installing deno..."
    curl -fsSL https://deno.land/install.sh | sh
    export DENO_DIR="$HOME/.deno"
    export PATH="$DENO_DIR/bin:$PATH"
    echo "✅ Deno installed: $(deno --version | head -1)"
fi

# Make sure deno is in PATH
export DENO_DIR="$HOME/.deno"
export PATH="$DENO_DIR/bin:$PATH"

# Start the bot
python src/bot.py
