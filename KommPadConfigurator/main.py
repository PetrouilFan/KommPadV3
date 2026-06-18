"""
KommPad Configurator - Main Application
=======================================
A system tray application for configuring and managing the KommPad macropad device.

Features:
- Automatic device detection and connection
- System tray interface with right-click menu
- Real-time configuration monitoring and updates
- Multi-threaded operation for responsive UI
- Performance-optimized device monitoring

Author: KommPad Team
Version: 3.0
"""

import serial
import serial.tools.list_ports
import time
import threading
import json
import os
import sys
from pynput.keyboard import Key, Controller
import subprocess
from device_detector import find_kommpad, get_last_port_info, ping_device, get_device_info
from button_handler import handle_button_press, handle_encoder_press, handle_encoder_rotation
from serial_utils import write_serial, set_serial_connection
import pystray
from PIL import Image
import webbrowser

# Initialize keyboard controller for global hotkeys
keyboard = Controller()

# Configuration file path
CONFIG_PATH = os.path.join(os.path.dirname(__file__), 'config.json')

# Application state - centralized storage for all runtime data
app_state = {
    'connected': False,                    # Is device currently connected?
    'device_port': None,                   # Current COM port (e.g., "COM12")
    'device_info': None,                   # Device information from config
    'serial_connection': None,             # Active serial connection object
    'config': None,                        # Loaded configuration data
    'tray_icon': None,                     # System tray icon instance
    'current_layer': 0,                    # Active layer (0-3)
    'device_monitoring_enabled': True,     # Auto-detection toggle
    'monitoring_thread_running': False     # Thread control flag
}

def load_config():
    """
    Load configuration from config.json file.
    
    Returns:
        dict: Configuration data, or None if loading fails
        
    Side Effects:
        Updates app_state['device_monitoring_enabled'] from settings
    """
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as config_file:
            config_data = json.load(config_file)
        
        # Extract device monitoring setting from config
        settings_section = config_data.get("settings", {})
        app_state['device_monitoring_enabled'] = settings_section.get("EnableDeviceMonitoring", True)
        
        print(f"✓ Configuration loaded successfully")
        print(f"  Device monitoring: {'Enabled' if app_state['device_monitoring_enabled'] else 'Disabled'}")
        
        return config_data
        
    except FileNotFoundError:
        print("⚠ Config file not found. Creating default configuration...")
        return create_default_config()
    except json.JSONDecodeError as e:
        print(f"✗ Invalid JSON in config file: {e}")
        print("  Using default settings for safety")
        app_state['device_monitoring_enabled'] = True
        return None
    except Exception as e:
        print(f"✗ Unexpected error loading config: {e}")
        app_state['device_monitoring_enabled'] = True
        return None

def create_default_config():
    """Create and save a default configuration file."""
    default_config = {
        "device": {
            "COM": "",
            "AccentColor": "#D51BBF"
        },
        "settings": {
            "MaxLayers": 4,
            "Layers": {
                "layer0": {"name": "Media"},
                "layer1": {"name": "Apps"}, 
                "layer2": {"name": "Layer 3"},
                "layer3": {"name": "Layer 4"}
            },
            "Brightness": 75,
            "ColorMode": "solid",
            "Colors": ["#FF0000", "#00FF00", "#0000FF", "#FFFF00"],
            "EnableDeviceMonitoring": True,
            "idleTimeout": 300
        },
        "mappings": {}
    }
    
    try:
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(default_config, f, indent=2)
        print("✓ Default configuration created")
        return default_config
    except Exception as e:
        print(f"✗ Failed to create default config: {e}")
        return default_config

def get_config_path():
    """
    Get the absolute path to the config.json file.
    
    Returns:
        str: Full path to configuration file
    """
    return CONFIG_PATH

def force_config_reload():
    """
    Force an immediate reload of the configuration file.
    This function can be called by the UI components.
    """
    print("🔄 Forcing configuration reload...")
    reload_config()

def read_serial(serial_connection, config):
    """
    Continuously monitor serial port for incoming commands from the device.
    
    This function runs in a separate thread and processes button/encoder events
    received from the KommPad device.
    
    Args:
        serial_connection (serial.Serial): Active serial connection
        config (dict): Current configuration data
        
    Thread Safety:
        This function is designed to run in a daemon thread and will exit
        when the connection is lost or the application shuts down.
    """
    print("📡 Starting serial communication monitor...")
    
    try:
        while app_state['connected'] and serial_connection.is_open:
            # Check for incoming data
            if serial_connection.in_waiting > 0:
                try:
                    # Read and decode incoming message
                    raw_line = serial_connection.readline()
                    message = raw_line.decode('utf-8', errors='replace').strip()
                    
                    if message:
                        print(f"📨 Received: {message}")
                        process_device_message(message, config)
                        
                except UnicodeDecodeError:
                    # Skip malformed messages silently
                    continue
                    
            # Small delay to prevent excessive CPU usage
            time.sleep(0.1)
            
    except serial.SerialException as e:
        print(f"🔌 Device disconnected: {e}")
        handle_device_disconnection()
    except PermissionError:
        print("🔌 Device disconnected (physically unplugged)")
        handle_device_disconnection()
    except Exception as e:
        print(f"⚠ Unexpected error in serial communication: {e}")
        handle_device_disconnection()

def process_device_message(message, config):
    """
    Process a single message received from the device.
    
    Args:
        message (str): Decoded message from device
        config (dict): Current configuration
    """
    # Parse the message into components
    message_parts = message.split()
    
    if len(message_parts) < 2:
        print(f"⚠ Malformed message (insufficient parts): {message}")
        return
    
    component_name = message_parts[0]
    layer_name = message_parts[1]
    
    try:
        # Route message to appropriate handler
        if component_name.startswith("button"):
            handle_button_press(config, component_name, layer_name)
        elif component_name.startswith("encoder"):
            handle_encoder_press(config, component_name, layer_name)
        else:
            print(f"⚠ Unknown component type: {component_name}")
            
    except (ValueError, IndexError, KeyError) as e:
        print(f"⚠ Error processing {component_name} on {layer_name}: {e}")
    except Exception as e:
        print(f"⚠ Unexpected error processing message: {e}")

def handle_device_disconnection():
    """Handle device disconnection events."""
    app_state['connected'] = False
    update_tray_status(connected=False)

def main():
    """
    Main application entry point.
    
    Initializes the system tray application, loads configuration,
    starts background threads, and manages the application lifecycle.
    """
    print("🚀 Starting KommPad Configurator...")
    print("=" * 50)
    
    # Load and validate configuration
    config = load_config()
    if not config:
        print("⚠ Failed to load configuration. Using minimal defaults.")
        config = {"device": {}, "settings": {}, "mappings": {}}
    else:
        device_name = config.get('device', {}).get('name', 'KommPad')
        print(f"✓ Configuration loaded for: {device_name}")
    
    # Store configuration in global state
    app_state['config'] = config
    
    # Initialize system tray interface
    print("🖥  Setting up system tray interface...")
    tray_icon = setup_tray_icon()
    
    # Display last connection information if available
    show_last_connection_info()
    
    # Start background services
    start_background_services(config)
    
    print("✓ KommPad Configurator is running")
    print("  Right-click the system tray icon for options")
    print("=" * 50)
    
    # Run the application (this blocks until quit)
    try:
        tray_icon.run()
    except KeyboardInterrupt:
        print("\n🛑 Shutdown requested via keyboard interrupt...")
    finally:
        cleanup_and_exit()

def show_last_connection_info():
    """Display information about the last successful connection."""
    last_connection_info = get_last_port_info()
    if last_connection_info:
        print(f"📌 Last connected to: {last_connection_info['port']}")
    else:
        print("📌 No previous connection history found")

def start_background_services(config):
    """Start all background threads and services."""
    print("🔧 Starting background services...")
    
    # Start device connection attempt
    connection_thread = threading.Thread(
        target=attempt_device_connection,
        args=(config,),
        daemon=True,
        name="DeviceConnection"
    )
    connection_thread.start()
    
    # Start configuration file monitoring
    config_watcher_thread = threading.Thread(
        target=watch_config_file,
        daemon=True,
        name="ConfigWatcher"
    )
    config_watcher_thread.start()
    
    # Start device monitoring for auto-reconnection
    device_monitor_thread = threading.Thread(
        target=monitor_for_new_devices,
        daemon=True,
        name="DeviceMonitor"
    )
    device_monitor_thread.start()
    
    print("✓ All background services started")

def attempt_device_connection(config):
    """
    Attempt to connect to the KommPad device.
    
    This function runs in a separate thread to avoid blocking the UI.
    """
    print("🔍 Searching for KommPad device...")
    
    # Brief delay to ensure tray icon is fully initialized
    time.sleep(1)
    
    # Attempt to find and connect to device
    serial_connection = find_kommpad(baudrate=9600, timeout=1, debug=False)
    
    if serial_connection:
        # Successfully connected
        establish_device_connection(serial_connection, config)
    else:
        # No device found
        print("❌ KommPad not found on any COM port")
        print("   Use the tray icon menu to retry connection")
        app_state['connected'] = False
        update_tray_status(connected=False)

def establish_device_connection(serial_connection, config):
    """
    Establish connection with the found device and start services.
    
    Args:
        serial_connection (serial.Serial): Connected serial object
        config (dict): Current configuration
    """
    # Update application state
    app_state['serial_connection'] = serial_connection
    set_serial_connection(serial_connection)  # Update serial utilities
    app_state['device_port'] = serial_connection.port
    app_state['connected'] = True
    app_state['device_info'] = config.get('device', {})
    
    print(f"✅ Connected to KommPad on {serial_connection.port}")
    update_tray_status(connected=True)
    
    # Send current configuration to device
    send_initial_configuration(serial_connection)
    
    # Start serial communication monitoring
    serial_thread = threading.Thread(
        target=read_serial,
        args=(serial_connection, config),
        daemon=True,
        name="SerialReader"
    )
    serial_thread.start()

def send_initial_configuration(serial_connection):
    """Send the current configuration to the newly connected device."""
    try:
        from device_detector import send_settings_to_macropad
        send_settings_to_macropad(serial_connection, app_state['config'])
        print("📤 Initial configuration sent to device")
    except Exception as e:
        print(f"⚠ Failed to send initial configuration: {e}")

def cleanup_and_exit():
    """
    Clean up resources and prepare for application shutdown.
    
    This function ensures all threads are stopped gracefully and
    all connections are closed properly.
    """
    print("🧹 Cleaning up resources...")
    
    # Stop all monitoring threads
    app_state['monitoring_thread_running'] = False
    
    # Give threads a moment to shut down gracefully
    time.sleep(0.5)
    
    # Close serial connection if open
    if app_state.get('serial_connection') and app_state['serial_connection'].is_open:
        try:
            app_state['serial_connection'].close()
            print("✓ Serial connection closed")
        except Exception as e:
            print(f"⚠ Error closing serial connection: {e}")
    
    print("✅ KommPad Configurator stopped cleanly")

def load_tray_image(connected=False):
    """
    Load the appropriate system tray icon based on connection status.
    
    Args:
        connected (bool): True if device is connected, False otherwise
        
    Returns:
        PIL.Image: Icon image for the system tray
    """
    try:
        # Determine which icon to load based on connection status
        if connected:
            icon_filename = 'Logo.png'
            icon_description = "connected"
        else:
            icon_filename = 'Logo_disconnected.png'
            icon_description = "disconnected"
        
        icon_path = os.path.join(os.path.dirname(__file__), 'assets', icon_filename)
        
        if os.path.exists(icon_path):
            print(f"📎 Loading {icon_description} tray icon")
            return Image.open(icon_path)
        else:
            print(f"⚠ Icon file not found: {icon_path}")
            return create_fallback_icon(connected)
            
    except Exception as e:
        print(f"⚠ Error loading tray icon: {e}")
        return create_fallback_icon(connected)

def create_fallback_icon(connected):
    """
    Create a simple colored fallback icon when image files are missing.
    
    Args:
        connected (bool): Connection status for color selection
        
    Returns:
        PIL.Image: Simple colored square icon
    """
    color = 'green' if connected else 'red'
    print(f"🎨 Creating fallback {color} icon")
    return Image.new('RGB', (64, 64), color=color)

def get_device_info_text():
    """Get formatted device information for the tray menu"""
    if app_state['connected'] and app_state['device_info']:
        info = app_state['device_info']
        return f"Device: {info.get('name', 'KommPad')}\nPort: {app_state['device_port']}\nStatus: Connected"
    else:
        return "Device: KommPad\nStatus: Disconnected"

def open_config_file():
    """Launch the UI configurator"""
    try:
        # Path to the UI configurator script
        ui_script_path = os.path.join(os.path.dirname(__file__), 'ConfiguratorUI', 'main_ui.py')
        
        if os.path.exists(ui_script_path):
            # Launch the UI configurator in a separate process
            python_executable = sys.executable
            subprocess.Popen([python_executable, ui_script_path])
            print("Launching KommPad UI Configurator...")
        else:
            print(f"UI configurator not found at: {ui_script_path}")
            # Fallback to opening config file with platform-appropriate tool
            if os.path.exists(CONFIG_PATH):
                if os.name == 'nt':  # Windows
                    os.startfile(CONFIG_PATH)
                elif sys.platform == 'linux':  # Linux
                    subprocess.call(['xdg-open', CONFIG_PATH])
                elif sys.platform == 'darwin':  # macOS
                    subprocess.call(['open', CONFIG_PATH])
            else:
                print(f"Config file not found at: {CONFIG_PATH}")
    except Exception as e:
        print(f"Error launching configurator: {e}")
        print(f"Exception details: {type(e).__name__}: {str(e)}")

def reload_config():
    """Reload the configuration file"""
    try:
        print("Reloading configuration...")
        config = load_config()
        if config:
            app_state['config'] = config
            # Device monitoring setting is updated in load_config()
            print(f"Configuration reloaded successfully for {config.get('device', {}).get('name', 'Unknown device')}")
            print(f"Device monitoring: {'Enabled' if app_state['device_monitoring_enabled'] else 'Disabled'}")
        else:
            print("Failed to reload configuration - using existing settings")
    except Exception as e:
        print(f"Error reloading config: {e}")
        # Attempt to reconnect
        reconnect_device()

def watch_config_file():
    """Watch for changes to the config file and reload when modified"""
    import time
    last_modified = 0
    
    try:
        if os.path.exists(CONFIG_PATH):
            last_modified = os.path.getmtime(CONFIG_PATH)
    except:
        pass
    
    while True:
        try:
            # Check if app is shutting down
            if not app_state.get('monitoring_thread_running', True):
                break
                
            if os.path.exists(CONFIG_PATH):
                current_modified = os.path.getmtime(CONFIG_PATH)
                if current_modified > last_modified:
                    time.sleep(0.1)  # Small delay to ensure file write is complete
                    reload_config()
                    
                    # Only send new settings if device is connected, don't reconnect unnecessarily
                    if app_state['connected'] and app_state['serial_connection']:
                        try:
                            # Import here to avoid circular imports
                            from device_detector import send_settings_to_macropad
                            send_settings_to_macropad(app_state['serial_connection'], app_state['config'])
                            print("Updated settings sent to macropad")
                        except Exception as e:
                            print(f"Error sending updated settings: {e}")
                            # Only reconnect if sending settings failed
                            print("Attempting to reconnect due to settings update failure...")
                            reconnect_device()
                    elif not app_state['connected'] and app_state.get('device_monitoring_enabled', True):
                        # Only try to reconnect if we're not connected and monitoring is enabled
                        print("Device not connected, attempting to reconnect...")
                        reconnect_device()
                    
                    last_modified = current_modified
            time.sleep(1)  # Check every second
        except Exception as e:
            print(f"Error watching config file: {e}")
            time.sleep(5)  # Wait longer on error

def reconnect_device():
    """Attempt to reconnect to the KommPad device"""
    try:
        print("Reconnecting to device...")
        update_tray_status(False)  # Show disconnected status
        
        # Stop current connection if exists
        if app_state['serial_connection'] and app_state['serial_connection'].is_open:
            try:
                app_state['serial_connection'].close()
            except:
                pass  # Ignore errors when closing
            app_state['serial_connection'] = None
        
        # Try to find device again (with reduced timeout for faster reconnection)
        ser = find_kommpad(baudrate=9600, timeout=1, debug=False)

        if ser:
            app_state['serial_connection'] = ser
            set_serial_connection(ser)  # Update serial_utils
            app_state['device_port'] = ser.port
            app_state['connected'] = True
            update_tray_status(True)
            
            # Send current configuration immediately after reconnection
            try:
                from device_detector import send_settings_to_macropad
                send_settings_to_macropad(ser, app_state['config'])
                print("Configuration sent to newly connected device")
            except Exception as e:
                print(f"Error sending configuration to device: {e}")
            
            # Start serial reading thread
            read_thread = threading.Thread(target=read_serial, args=(ser, app_state['config']), daemon=True)
            read_thread.start()

            print(f"Reconnected to KommPad on {ser.port}")
        else:
            app_state['connected'] = False
            app_state['device_port'] = None
            print("Reconnection failed - device not found")
    except Exception as e:
        print(f"Error during reconnection: {e}")
        app_state['connected'] = False
        app_state['device_port'] = None

def monitor_for_new_devices():
    """Monitor for new devices being plugged in when disconnected"""
    import time
    last_ports = set()
    consecutive_errors = 0
    max_errors = 3
    
    # Set monitoring thread as running
    app_state['monitoring_thread_running'] = True
    
    # Get initial list of COM ports
    try:
        current_ports = set(port.device for port in serial.tools.list_ports.comports())
        last_ports = current_ports.copy()
        consecutive_errors = 0
    except Exception as e:
        print(f"Error getting initial COM ports: {e}")
        current_ports = set()
        last_ports = set()
        consecutive_errors += 1
    
    print(f"Device monitor started - Monitoring: {'Enabled' if app_state['device_monitoring_enabled'] else 'Disabled'}")
    
    while app_state['monitoring_thread_running']:
        try:
            # Only monitor if enabled in settings and when disconnected
            if app_state['device_monitoring_enabled'] and not app_state['connected']:
                # Get current COM ports (this is the main performance impact)
                current_ports = set(port.device for port in serial.tools.list_ports.comports())
                
                # Check if any new ports have been added
                new_ports = current_ports - last_ports
                
                if new_ports:
                    print(f"New COM port(s) detected: {', '.join(new_ports)}")
                    
                    # Try to connect to new ports, but limit to prevent excessive attempts
                    for port in list(new_ports)[:3]:  # Limit to 3 new ports max per cycle
                        # Check if monitoring is still enabled before attempting connection
                        if not app_state['device_monitoring_enabled']:
                            break
                            
                        try:
                            print(f"Checking if {port} is a KommPad...")
                            # Use a very short timeout for quick detection
                            ser = find_kommpad(baudrate=9600, timeout=0.3, debug=False)
                            
                            if ser:
                                print(f"KommPad detected on new port: {ser.port}")
                                
                                # Update app state
                                app_state['serial_connection'] = ser
                                set_serial_connection(ser)
                                app_state['device_port'] = ser.port
                                app_state['connected'] = True
                                update_tray_status(True)
                                
                                # Send current configuration
                                try:
                                    from device_detector import send_settings_to_macropad
                                    send_settings_to_macropad(ser, app_state['config'])
                                    print("Configuration sent to newly detected device")
                                except Exception as e:
                                    print(f"Error sending configuration to newly detected device: {e}")
                                
                                # Start serial reading thread
                                read_thread = threading.Thread(target=read_serial, args=(ser, app_state['config']), daemon=True)
                                read_thread.start()
                                
                                print(f"Auto-connected to KommPad on {ser.port}")
                                break  # Stop checking other new ports
                                
                        except Exception:
                            # Silently continue if this port isn't a KommPad
                            pass
                
                # Update the list of known ports
                last_ports = current_ports.copy()
                consecutive_errors = 0  # Reset error counter on success
                
                # Dynamic sleep interval based on connection state and monitoring enabled
                time.sleep(3)  # Check every 3 seconds when monitoring is enabled and disconnected
                
            elif app_state['device_monitoring_enabled'] and app_state['connected']:
                # If connected and monitoring enabled, check less frequently and just update port list
                try:
                    current_ports = set(port.device for port in serial.tools.list_ports.comports())
                    last_ports = current_ports.copy()
                    consecutive_errors = 0
                except:
                    consecutive_errors += 1
                
                # Much longer sleep when connected (device monitoring not critical)
                time.sleep(10)  # Check every 10 seconds when connected
            
            else:
                # Monitoring is disabled - sleep longer and just check if it gets re-enabled
                time.sleep(5)  # Check every 5 seconds if monitoring gets re-enabled
            
        except Exception as e:
            consecutive_errors += 1
            if consecutive_errors <= max_errors:
                print(f"Error in device monitor: {e}")
            
            # Exponential backoff on repeated errors
            error_sleep = min(10 + (consecutive_errors * 2), 30)  # Max 30 seconds
            time.sleep(error_sleep)
    
    print("Device monitoring thread stopped")

def quit_application(icon, item):
    """Quit the application"""
    print("Shutting down KommPad Configurator...")
    
    # Stop device monitoring thread
    app_state['monitoring_thread_running'] = False
    
    # Close serial connection
    if app_state['serial_connection'] and app_state['serial_connection'].is_open:
        try:
            app_state['serial_connection'].close()
        except Exception as e:
            print(f"Error closing serial connection during quit: {e}")
    
    # Stop the tray icon
    try:
        icon.stop()
    except Exception as e:
        print(f"Error stopping tray icon: {e}")

def update_tray_status(connected):
    """Update the tray icon to reflect connection status"""
    try:
        if app_state['tray_icon']:
            app_state['connected'] = connected
            new_image = load_tray_image(connected)
            app_state['tray_icon'].icon = new_image
            
            # Update tooltip
            tooltip = f"KommPad - {'Connected' if connected else 'Disconnected'}"
            if connected and app_state['device_port']:
                tooltip += f" ({app_state['device_port']})"
            tooltip += "\nRight-click for menu"
            app_state['tray_icon'].title = tooltip
    except Exception as e:
        print(f"Error updating tray status: {e}")

def toggle_device_monitoring(icon, item):
    """Toggle device monitoring on/off"""
    try:
        app_state['device_monitoring_enabled'] = not app_state['device_monitoring_enabled']
        
        # Update the config file with the new setting
        config = {}
        if os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, 'r') as f:
                config = json.load(f)
        
        # Update settings section
        if "settings" not in config:
            config["settings"] = {}
        
        config["settings"]["EnableDeviceMonitoring"] = app_state['device_monitoring_enabled']
        
        # Save config file
        with open(CONFIG_PATH, 'w') as f:
            json.dump(config, f, indent=2)
        
        # Update app config
        app_state['config'] = config
        
        status = "enabled" if app_state['device_monitoring_enabled'] else "disabled"
        print(f"Device monitoring {status}")
        
        # Update the tray menu to reflect new state
        if app_state['tray_icon']:
            app_state['tray_icon'].menu = create_tray_menu()
        
    except Exception as e:
        print(f"Error toggling device monitoring: {e}")

def create_tray_menu():
    """Create the context menu for the tray icon"""
    monitoring_text = "🔍 Disable Auto-Detection" if app_state['device_monitoring_enabled'] else "🔍 Enable Auto-Detection"
    
    return pystray.Menu(
        pystray.MenuItem("📋 Open Configurator", lambda icon, item: open_config_file(), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("🔄 Reconnect Device", lambda icon, item: reconnect_device()),
        pystray.MenuItem("🔃 Reload Config", lambda icon, item: reload_config()),
        pystray.MenuItem(monitoring_text, toggle_device_monitoring),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("❌ Quit", quit_application)
    )

def setup_tray_icon():
    """Setup and run the system tray icon"""
    # Load initial image (disconnected)
    image = load_tray_image(False)
    
    # Create tray icon - simplified approach
    app_state['tray_icon'] = pystray.Icon(
        "KommPad",
        image,
        "KommPad - Disconnected\nRight-click for menu",
        menu=create_tray_menu()
    )
    
    return app_state['tray_icon']

if __name__ == "__main__":
    main()