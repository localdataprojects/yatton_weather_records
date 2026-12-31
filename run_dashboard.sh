#!/usr/bin/env bash
# Guided first-time setup and launcher for the Yatton Garden Weather dashboard.
# Targets Ubuntu/Debian Linux.

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

CONF_FILE=".dashboard.conf"
PID_FILE=".dashboard.pid"
LOG_FILE="streamlit.log"
VENV_DIR=".venv"
LOCAL_DAILY_CSV="data/local/local_daily.csv"
OPEN_METEO_CSV="data/open_meteo/yatton.csv"

# Default settings
LAUNCH_MODE="background"
PORT="8501"
AUTO_OPEN_BROWSER="true"
ALLOW_LAN="false"

# CLI flags
FLAG_YES="false"
FLAG_SETTINGS="false"
FLAG_STOP="false"

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTION]

Guided first-time setup and launcher for Yatton Garden Weather.

Options:
  -y, --yes             Launch immediately using saved settings
      --settings        Open the settings menu
      --setup           Alias for --settings
      --stop            Stop a running background dashboard instance
  -h, --help            Show this help message and exit
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -y|--yes)
                FLAG_YES="true"
                shift
                ;;
            --settings|--setup)
                FLAG_SETTINGS="true"
                shift
                ;;
            --stop)
                FLAG_STOP="true"
                shift
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                echo "Error: Unknown option '$1'." >&2
                usage >&2
                exit 1
                ;;
        esac
    done
}

is_valid_port() {
    local p="$1"
    [[ "$p" =~ ^[1-9][0-9]*$ ]] && (( 10#$p >= 1024 && 10#$p <= 65535 ))
}

load_config() {
    [[ -f "$CONF_FILE" ]] || return 0
    local line key val
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
        [[ "$line" == *=* ]] || continue
        key="${line%%=*}"
        val="${line#*=}"
        # Trim surrounding whitespace and optional double quotes
        key="${key//[[:space:]]/}"
        val="${val#"${val%%[![:space:]]*}"}"
        val="${val%"${val##*[![:space:]]}"}"
        val="${val#\"}"
        val="${val%\"}"
        case "$key" in
            LAUNCH_MODE)
                if [[ "$val" == "background" || "$val" == "foreground" ]]; then
                    LAUNCH_MODE="$val"
                fi
                ;;
            PORT)
                if is_valid_port "$val"; then
                    PORT="$val"
                fi
                ;;
            AUTO_OPEN_BROWSER)
                if [[ "$val" == "true" || "$val" == "false" ]]; then
                    AUTO_OPEN_BROWSER="$val"
                fi
                ;;
            ALLOW_LAN)
                if [[ "$val" == "true" || "$val" == "false" ]]; then
                    ALLOW_LAN="$val"
                fi
                ;;
        esac
    done < "$CONF_FILE"
}

save_config() {
    local tmp_file="${CONF_FILE}.part"
    cat > "$tmp_file" <<EOF
# Local settings for run_dashboard.sh.
LAUNCH_MODE=${LAUNCH_MODE}
PORT=${PORT}
AUTO_OPEN_BROWSER=${AUTO_OPEN_BROWSER}
ALLOW_LAN=${ALLOW_LAN}
EOF
    mv -f "$tmp_file" "$CONF_FILE"
}

confirm() {
    local prompt="$1"
    local default="${2:-n}"
    local reply hint

    if [[ "$default" == "y" ]]; then
        hint="[Y/n]"
    else
        hint="[y/N]"
    fi

    while true; do
        if ! read -r -p "${prompt} ${hint}: " reply; then
            echo "" >&2
            echo "Input closed; aborting." >&2
            exit 1
        fi
        reply="${reply,,}"
        if [[ -z "$reply" ]]; then
            [[ "$default" == "y" ]] && return 0 || return 1
        fi
        case "$reply" in
            y|yes) return 0 ;;
            n|no)  return 1 ;;
            *) echo "Please answer y or n." ;;
        esac
    done
}

bool_label() {
    [[ "$1" == "true" ]] && echo "yes" || echo "no"
}

get_bind_address() {
    if [[ "$ALLOW_LAN" == "true" ]]; then
        echo "0.0.0.0"
    else
        echo "127.0.0.1"
    fi
}

print_lan_urls() {
    [[ "$ALLOW_LAN" == "true" ]] || return 0
    local ips="" ip found="false"
    if command -v hostname >/dev/null 2>&1; then
        ips="$(hostname -I 2>/dev/null || true)"
    fi
    for ip in $ips; do
        if [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && "$ip" != 127.* ]]; then
            echo "  LAN URL:      http://${ip}:${PORT}"
            found="true"
        fi
    done
    if [[ "$found" == "false" ]]; then
        echo "  LAN access is enabled on port ${PORT} (run 'hostname -I' to find this computer's IP address)."
    fi
}

print_settings_summary() {
    echo "Current settings:"
    echo "  Launch mode:  ${LAUNCH_MODE}"
    echo "  Server port:  ${PORT}"
    echo "  Open browser: $(bool_label "$AUTO_OPEN_BROWSER")"
    echo "  LAN access:   $(bool_label "$ALLOW_LAN") ($(get_bind_address))"
}

check_prerequisites() {
    if ! command -v python3 >/dev/null 2>&1; then
        cat >&2 <<EOF
Error: python3 is not installed.
On Ubuntu/Debian, install Python 3.10+ and venv support with:
  sudo apt update && sudo apt install -y python3 python3-venv python3-pip
EOF
        exit 1
    fi

    if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
        local py_ver
        py_ver="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
        cat >&2 <<EOF
Error: Python 3.10 or newer is required (found ${py_ver}).
On Ubuntu/Debian, upgrade Python and install venv support before running this script again.
EOF
        exit 1
    fi

    if ! python3 -c 'import venv, ensurepip' 2>/dev/null; then
        local py_minor venv_pkg
        py_minor="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
        venv_pkg="python${py_minor}-venv"
        cat >&2 <<EOF
Error: Python venv support (ensurepip) is missing.
On Ubuntu/Debian, install it with:
  sudo apt update && sudo apt install -y ${venv_pkg}
EOF
        exit 1
    fi
}

install_core_deps() {
    if [[ ! -d "$VENV_DIR" ]]; then
        echo "Creating virtual environment in ${VENV_DIR}/..."
        python3 -m venv "$VENV_DIR"
    fi

    echo "Upgrading pip..."
    "${VENV_DIR}/bin/python" -m pip install --upgrade pip

    echo "Installing dependencies from requirements.txt..."
    "${VENV_DIR}/bin/pip" install -r requirements.txt
}

recreate_or_update_venv() {
    check_prerequisites
    echo ""
    echo "Virtual environment maintenance:"
    echo "  1. Update packages in existing ${VENV_DIR}/"
    echo "  2. Delete and recreate ${VENV_DIR}/ from scratch"
    echo "  3. Cancel"
    local choice
    if ! read -r -p "Choose an option [1-3]: " choice; then
        echo "" >&2
        echo "Cancelled."
        return 0
    fi
    case "$choice" in
        1)
            install_core_deps
            echo "Virtual environment updated."
            ;;
        2)
            if confirm "Delete ${VENV_DIR}/ and reinstall everything?" "n"; then
                rm -rf "$VENV_DIR"
                install_core_deps
                echo "Virtual environment recreated."
            else
                echo "Cancelled."
            fi
            ;;
        *)
            echo "Cancelled."
            ;;
    esac
}

check_data_files() {
    if [[ ! -f "$LOCAL_DAILY_CSV" ]]; then
        echo "Warning: ${LOCAL_DAILY_CSV} was not found."
        echo "Run the Phase 1 pipeline first: ${VENV_DIR}/bin/python scripts/run_pipeline.py"
    fi
    if [[ ! -f "$OPEN_METEO_CSV" ]]; then
        echo "Note: ${OPEN_METEO_CSV} was not found."
        echo "You can fetch Yatton context data with: ${VENV_DIR}/bin/python scripts/pull_weather.py"
    fi
}

manage_open_meteo_data() {
    while true; do
        echo ""
        echo "Yatton Open-Meteo context data:"
        echo "  1. Check current date range (--status)"
        echo "  2. Preview refresh without calling the API (--dry-run)"
        echo "  3. Refresh ${OPEN_METEO_CSV} from Open-Meteo"
        echo "  4. Back"
        local choice
        if ! read -r -p "Choose an option [1-4]: " choice; then
            echo ""
            return 0
        fi
        case "$choice" in
            1)
                "${VENV_DIR}/bin/python" scripts/pull_weather.py --status || echo "Could not read status."
                ;;
            2)
                "${VENV_DIR}/bin/python" scripts/pull_weather.py --dry-run || echo "Dry run failed."
                ;;
            3)
                "${VENV_DIR}/bin/python" scripts/pull_weather.py || echo "Refresh failed."
                ;;
            4|"")
                return 0
                ;;
            *)
                echo "Please choose a number between 1 and 4."
                ;;
        esac
    done
}

prompt_launch_preferences() {
    echo ""
    echo "Launch preferences (defaults: background, port 8501, open browser automatically):"
    if ! confirm "Customise launch preferences?" "n"; then
        return 0
    fi

    echo "  1. Background (logs to ${LOG_FILE})"
    echo "  2. Foreground (runs in this terminal)"
    local mode_choice
    if ! read -r -p "Launch mode [1-2] (current: ${LAUNCH_MODE}): " mode_choice; then
        echo "" >&2
        echo "Input closed; aborting." >&2
        exit 1
    fi
    case "$mode_choice" in
        1) LAUNCH_MODE="background" ;;
        2) LAUNCH_MODE="foreground" ;;
        "") ;;
        *) echo "Keeping launch mode: ${LAUNCH_MODE}." ;;
    esac

    local port_input
    if ! read -r -p "Server port [1024-65535] (current: ${PORT}): " port_input; then
        echo "" >&2
        echo "Input closed; aborting." >&2
        exit 1
    fi
    if [[ -n "$port_input" ]]; then
        if is_valid_port "$port_input"; then
            PORT="$port_input"
        else
            echo "Invalid port '${port_input}'. Keeping ${PORT}."
        fi
    fi

    local open_default="y"
    [[ "$AUTO_OPEN_BROWSER" == "false" ]] && open_default="n"
    if confirm "Open your browser automatically when launching?" "$open_default"; then
        AUTO_OPEN_BROWSER="true"
    else
        AUTO_OPEN_BROWSER="false"
    fi

    local lan_default="n"
    [[ "$ALLOW_LAN" == "true" ]] && lan_default="y"
    if confirm "Allow access from other devices on your local network?" "$lan_default"; then
        ALLOW_LAN="true"
    else
        ALLOW_LAN="false"
    fi
}

desktop_session_detected() {
    [[ -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" ]]
}

get_running_pid() {
    [[ -f "$PID_FILE" ]] || return 1
    local pid cmdline proc_cwd repo_cwd
    pid="$(tr -d '[:space:]' < "$PID_FILE" 2>/dev/null || true)"
    if [[ ! "$pid" =~ ^[1-9][0-9]*$ ]]; then
        rm -f "$PID_FILE"
        return 1
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
        rm -f "$PID_FILE"
        return 1
    fi
    if [[ -d /proc ]]; then
        if [[ ! -r "/proc/${pid}/cmdline" ]]; then
            return 1
        fi
        cmdline="$(tr '\0' ' ' < "/proc/${pid}/cmdline" 2>/dev/null || true)"
        if [[ "$cmdline" != *streamlit* || "$cmdline" != *scripts/app.py* ]]; then
            rm -f "$PID_FILE"
            return 1
        fi
        if [[ -L "/proc/${pid}/cwd" ]]; then
            proc_cwd="$(readlink -f "/proc/${pid}/cwd" 2>/dev/null || true)"
            repo_cwd="$(readlink -f "$PWD" 2>/dev/null || true)"
            if [[ -n "$proc_cwd" && -n "$repo_cwd" && "$proc_cwd" != "$repo_cwd" ]]; then
                rm -f "$PID_FILE"
                return 1
            fi
        fi
    fi
    echo "$pid"
    return 0
}

port_in_use() {
    local check_port="$1"
    "${VENV_DIR}/bin/python" -c \
        "import socket, sys; s = socket.socket(); s.settimeout(0.3); sys.exit(0 if s.connect_ex(('127.0.0.1', int(sys.argv[1]))) == 0 else 1)" \
        "$check_port" 2>/dev/null
}

stop_dashboard() {
    local pid
    if ! pid="$(get_running_pid)"; then
        echo "Dashboard is not running in the background."
        return 0
    fi

    echo "Stopping dashboard (PID ${pid})..."
    kill "$pid" 2>/dev/null || true

    local i
    for (( i = 0; i < 10; i++ )); do
        if ! kill -0 "$pid" 2>/dev/null; then
            rm -f "$PID_FILE"
            echo "Dashboard stopped."
            return 0
        fi
        sleep 0.5
    done

    echo "Dashboard (PID ${pid}) did not stop cleanly within 5 seconds." >&2
    return 1
}

open_browser_if_enabled() {
    local url="$1"
    if [[ "$AUTO_OPEN_BROWSER" == "true" ]] && desktop_session_detected && command -v xdg-open >/dev/null 2>&1; then
        nohup xdg-open "$url" </dev/null >/dev/null 2>&1 &
    fi
}

launch_dashboard() {
    local url="http://127.0.0.1:${PORT}"
    local running_pid

    if running_pid="$(get_running_pid)"; then
        echo "Dashboard is already running (PID ${running_pid}) at ${url}."
        if [[ "$FLAG_YES" == "true" ]]; then
            return 0
        fi
        local action
        if ! read -r -p "Dashboard is already running. [r] Restart, [s] Stop, or [q] Exit [q]: " action; then
            echo ""
            exit 0
        fi
        action="${action,,}"
        case "$action" in
            r|restart)
                stop_dashboard
                ;;
            s|stop)
                stop_dashboard
                exit 0
                ;;
            *)
                exit 0
                ;;
        esac
    fi

    if port_in_use "$PORT"; then
        echo "Error: port ${PORT} is already in use by another process." >&2
        echo "Stop the existing process or choose another port with ./run_dashboard.sh --settings." >&2
        exit 1
    fi

    check_data_files

    local bind_address
    bind_address="$(get_bind_address)"

    if [[ "$LAUNCH_MODE" == "foreground" ]]; then
        local headless="true"
        if [[ "$AUTO_OPEN_BROWSER" == "true" ]] && desktop_session_detected; then
            headless="false"
        fi
        echo "Starting Yatton Garden Weather in the foreground on ${url} (press Ctrl+C to stop)..."
        print_lan_urls
        exec "${VENV_DIR}/bin/streamlit" run scripts/app.py --server.address "$bind_address" --server.port "$PORT" --server.headless "$headless"
    fi

    echo "Starting Yatton Garden Weather in the background on ${url}..."
    nohup "${VENV_DIR}/bin/streamlit" run scripts/app.py --server.address "$bind_address" --server.port "$PORT" --server.headless true </dev/null > "$LOG_FILE" 2>&1 &
    local pid="$!"
    echo "$pid" > "$PID_FILE"

    local i started="false"
    for (( i = 0; i < 16; i++ )); do
        if ! kill -0 "$pid" 2>/dev/null; then
            rm -f "$PID_FILE"
            echo "Error: Dashboard failed to start. Last 20 lines of ${LOG_FILE}:" >&2
            tail -n 20 "$LOG_FILE" >&2 || true
            exit 1
        fi
        if port_in_use "$PORT"; then
            started="true"
            break
        fi
        sleep 0.5
    done

    if [[ "$started" == "true" ]]; then
        echo "Dashboard started at ${url} (PID ${pid}, logs: ${LOG_FILE})."
        print_lan_urls
    else
        echo "Dashboard process started (PID ${pid}, logs: ${LOG_FILE}), but port ${PORT} is still starting up."
        echo "Check ${LOG_FILE} if ${url} does not respond shortly."
        print_lan_urls
    fi
    echo "Run ./run_dashboard.sh --stop to stop it."
    open_browser_if_enabled "$url"
}

settings_menu() {
    while true; do
        echo ""
        echo "Yatton Garden Weather settings"
        echo "------------------------------"
        echo "  1. Launch mode: ${LAUNCH_MODE}"
        echo "  2. Server port: ${PORT}"
        echo "  3. Open browser automatically: $(bool_label "$AUTO_OPEN_BROWSER")"
        echo "  4. Allow local network access: $(bool_label "$ALLOW_LAN") ($(get_bind_address))"
        echo "  5. Check or refresh Yatton Open-Meteo context data"
        echo "  6. Recreate or update virtual environment and reinstall dependencies"
        echo "  7. Launch dashboard"
        echo "  8. Quit"
        echo ""
        local choice
        if ! read -r -p "Choose an option [1-8]: " choice; then
            echo ""
            exit 0
        fi
        case "$choice" in
            1)
                if [[ "$LAUNCH_MODE" == "background" ]]; then
                    LAUNCH_MODE="foreground"
                else
                    LAUNCH_MODE="background"
                fi
                save_config
                echo "Launch mode set to ${LAUNCH_MODE}."
                ;;
            2)
                local port_input
                if ! read -r -p "Enter server port [1024-65535] (current: ${PORT}): " port_input; then
                    echo ""
                    exit 0
                fi
                if is_valid_port "$port_input"; then
                    PORT="$port_input"
                    save_config
                    echo "Server port set to ${PORT}."
                else
                    echo "Invalid port. Enter a number between 1024 and 65535."
                fi
                ;;
            3)
                if [[ "$AUTO_OPEN_BROWSER" == "true" ]]; then
                    AUTO_OPEN_BROWSER="false"
                else
                    AUTO_OPEN_BROWSER="true"
                fi
                save_config
                echo "Open browser automatically set to $(bool_label "$AUTO_OPEN_BROWSER")."
                ;;
            4)
                if [[ "$ALLOW_LAN" == "true" ]]; then
                    ALLOW_LAN="false"
                    save_config
                    echo "Local network access disabled (binding to 127.0.0.1 only)."
                else
                    ALLOW_LAN="true"
                    save_config
                    echo "Local network access enabled (binding to 0.0.0.0 — use on trusted networks only)."
                fi
                ;;
            5)
                manage_open_meteo_data
                ;;
            6)
                recreate_or_update_venv
                ;;
            7)
                launch_dashboard
                exit 0
                ;;
            8|q|Q)
                exit 0
                ;;
            *)
                echo "Please choose a number between 1 and 8."
                ;;
        esac
    done
}

fresh_setup() {
    echo "Yatton Garden Weather first-time setup"
    echo "--------------------------------------"
    check_prerequisites
    install_core_deps
    prompt_launch_preferences
    save_config
    echo "Saved preferences to ${CONF_FILE}."

    check_data_files
    echo ""
    if [[ "$FLAG_YES" == "true" ]] || confirm "Setup complete. Launch dashboard now?" "y"; then
        launch_dashboard
    else
        echo "Setup complete. Run ./run_dashboard.sh whenever you are ready to launch."
    fi
}

migrate_existing_venv() {
    echo "Yatton Garden Weather setup"
    echo "---------------------------"
    echo "Detected an existing ${VENV_DIR}/ environment. Reusing it."
    prompt_launch_preferences
    save_config
    echo "Saved preferences to ${CONF_FILE}."

    check_data_files
    echo ""
    if [[ "$FLAG_YES" == "true" ]] || confirm "Launch dashboard now?" "y"; then
        launch_dashboard
    else
        echo "Run ./run_dashboard.sh whenever you are ready to launch."
    fi
}

main() {
    parse_args "$@"

    if [[ "$FLAG_STOP" == "true" ]]; then
        stop_dashboard
        exit 0
    fi

    if [[ ! -x "${VENV_DIR}/bin/streamlit" ]]; then
        if [[ "$FLAG_YES" == "true" ]]; then
            echo "First-time setup is required before launching."
        fi
        fresh_setup
        exit 0
    fi

    if [[ ! -f "$CONF_FILE" ]]; then
        migrate_existing_venv
        exit 0
    fi

    load_config

    if [[ "$FLAG_YES" == "true" ]]; then
        launch_dashboard
        exit 0
    fi

    if [[ "$FLAG_SETTINGS" == "true" ]]; then
        settings_menu
        exit 0
    fi

    echo "Yatton Garden Weather"
    echo "---------------------"
    print_settings_summary
    echo ""
    if confirm "Launch dashboard now? (n opens settings)" "y"; then
        launch_dashboard
    else
        settings_menu
    fi
}

main "$@"
