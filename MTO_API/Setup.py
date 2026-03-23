import logging
import sys
import subprocess
from pathlib import Path
from logger_config import setup_logger
setup_logger()
# --- Configuration ---
VENV_DIR = "venv"
WHEELS_DIR = "local_wheels"
REQUIREMENTS_FILE = "requirements.txt"
MANAGE_PY_FILE = "manage.py"
BUILD_EXE = "build_exe.py"
DOWNLOADS_DIR = "Downloads"
EXE_GENERATOR_FILE="ExeGenerator.py"
SEED_ALL="seed_all"
MANAGE_COMMAND= "manage.py"
# ---------------------

logger = logging.getLogger(__name__)

def run_command(command, error_message, capture_output=True):
    """Runs a command, streaming or capturing output, and exits if it fails."""
    try:
        command_name = Path(command[0]).name if command else "setup process command"
        logger.info(f"--- Running command: {command_name} ---")
        if capture_output:
            process = subprocess.run(
                command, check=True, capture_output=True, text=True, encoding='utf-8'
            )
        else:
            process = subprocess.run(command, check=True)
        
        logger.info("--- Command successful ---\n")
        return process

    except subprocess.CalledProcessError as e:
        logger.info(f"!!! ERROR: {error_message} !!!")
        if capture_output and e.stdout:
            logger.info(f"--- STDOUT ---\n{e.stdout}")
        if capture_output and e.stderr:
            logger.info(f"--- STDERR ---\n{e.stderr}")
        sys.exit(1)
    except FileNotFoundError:
        logger.info(f"!!! ERROR: Command '{command[0]}' not found. Is Python/venv installed and in your PATH? !!!")
        sys.exit(1)

def perform_pre_flight_checks(requirements_path, wheels_path):
    """Checks if required files and directories exist before starting."""
    logger.info("--- Performing pre-flight checks... ---")
    if not requirements_path.is_file():
        logger.info(f"!!! ERROR: '{REQUIREMENTS_FILE}' not found. This file is required.")
        sys.exit(1)
        
    if not wheels_path.is_dir():
        logger.info(f"!!! ERROR: '{WHEELS_DIR}' directory not found. This script requires local wheel files.")
        sys.exit(1)
    logger.info("--- Checks passed ---\n")

def create_virtual_environment(venv_path):
    """Creates the virtual environment if it doesn't already exist."""
    if not venv_path.is_dir():
        logger.info(f"--- Step 1: Creating virtual environment in '{VENV_DIR}'... ---")
        create_venv_command = [sys.executable, "-m", "venv", VENV_DIR]
        run_command(create_venv_command, "Failed to create virtual environment.")
    else:
        logger.info(f"--- Step 1: Virtual environment '{VENV_DIR}' already exists. Skipping creation. ---\n")

def get_venv_executables(venv_path):
    """Determines the correct paths for the venv's python and pip executables."""
    if sys.platform == "win32":
        venv_python = venv_path / "Scripts" / "python.exe"
    else:
        venv_python = venv_path / "bin" / "python"
    
    pip_command_base = [str(venv_python), "-m", "pip"]
    return venv_python, pip_command_base

def upgrade_pip(pip_command_base):
    """Upgrades pip within the virtual environment."""
    logger.info("--- Upgrading pip... ---")
    upgrade_pip_command = pip_command_base + ["install", "--upgrade", "pip"]
    run_command(upgrade_pip_command, "Failed to upgrade pip.")

def install_build_dependencies(pip_command_base, wheels_path):
    """Installs essential build packages like setuptools and wheel."""
    logger.info(f"--- Step 2: Installing build dependencies (setuptools, wheel) from '{WHEELS_DIR}'... ---")
    install_build_deps_command = pip_command_base + [
        "install",
        "--no-index",
        f"--find-links={wheels_path}",
        "setuptools",
        "wheel",
    ]
    run_command(install_build_deps_command, "Failed to install setuptools and wheel.", capture_output=False)

def install_requirements_from_wheels(pip_command_base, wheels_path, requirements_path):
    """Installs all packages listed in the requirements file from the local wheels."""
    logger.info(f"--- Step 3: Installing all packages from '{WHEELS_DIR}'... ---")
    install_reqs_command = pip_command_base + [
        "install",
        "--no-index",
        f"--find-links={wheels_path}",
        "-r",
        str(requirements_path),
    ]
    run_command(install_reqs_command, f"Failed to install packages from '{WHEELS_DIR}'.", capture_output=False)
    logger.info(f"--- Successfully installed all packages. ---")

def run_django_migrations(venv_python, manage_py_path):
    """Runs the 'migrate' command using the project's manage.py."""
    if not manage_py_path.is_file():
        logger.info(f"--- Step 5: WARNING: '{MANAGE_PY_FILE}' not found. Skipping migration command. ---")
    else:
        logger.info(f"--- Step 5: Running Django migrations... ---")
        migrate_command = [str(venv_python), str(manage_py_path), "migrate"]
        run_command(migrate_command, "Failed to run Django migrations.", capture_output=False)

def run_seeding_function(venv_python, manage_command,seed_all):
    """
        Executes a Django management command for seed_all
    """
    seed_all_command=[str(venv_python) , str(manage_command), str(seed_all)]
    logger.info(f"--- Running '{seed_all_command}' to seed data into database... ---")
    run_command(seed_all_command, f"Failed to run '{seed_all_command}'.", capture_output=False)
    logger.info(f"seed data into database successfully completed")

def print_completion_message():
    """Prints final instructions on how to activate the virtual environment."""
    logger.info("Setup complete!")
    if sys.platform == "win32":
        logger.info(f"To activate the virtual environment, run: .\\{VENV_DIR}\\Scripts\\activate")
    else:
        logger.info(f"To activate the virtual environment, run: source {VENV_DIR}/bin/activate")

def run_build_exe(venv_python, build_exe_path,exe_generator_path):
    """Runs the build_exe.py script using the virtual environment's Python."""
    if not build_exe_path.is_file():
        logger.info(f"--- WARNING: '{BUILD_EXE}' not found. Skipping EXE build step. ---")
        return
    
    """This Block applies a conditional statement for creating a EXE or no"""
    Build_EXE_Condition=True
    while Build_EXE_Condition:
        user_choice = input(f"\033[93m----->>>>>>>>Do you wish to create EXE? (y/n) <<<<<<<<<----- : \033[0m").strip().lower()
        if user_choice in ["y", "yes"]:
            logger.info("--- Building the executable exe ... ---")
            build_exe_command = [str(venv_python), str(build_exe_path)]
            run_command(build_exe_command, f"Failed to run '{build_exe_path}'.", capture_output=False)
            Build_EXE_Condition = False
        elif user_choice in ["n", "no"]:
            logger.info("--- Skipping EXE Genaration & Running the Application Directly... ---")
            exe_generator_command = [str(venv_python), str(exe_generator_path)]
            run_command(exe_generator_command, f"Failed to run '{exe_generator_command}'.", capture_output=False)
            Build_EXE_Condition=False
        else:
            logger.warning("Please enter 'y','yes' or 'n','no'.")

def create_downloads_dir(downloads_path):
    """Creates the Downloads directory if it doesn't exist."""
    if not downloads_path.is_dir():
        logger.info(f"--- Step 4: Creating '{DOWNLOADS_DIR}' directory for download report files... ---")
        try:
            downloads_path.mkdir(parents=True, exist_ok=True)
            logger.info(f"--- '{DOWNLOADS_DIR}' directory created successfully. ---\n")
        except Exception as e:
            logger.info(f"!!! Step 4: ERROR: Failed to create '{DOWNLOADS_DIR}' directory. {e} !!!")
            sys.exit(1)
    else:
        logger.info(f"--- '{DOWNLOADS_DIR}' directory already exists. Skipping creation. ---\n")

def main():
    """Main function to orchestrate the setup process."""
    current_dir = Path.cwd()
    venv_path = current_dir / VENV_DIR
    wheels_path = current_dir / WHEELS_DIR
    requirements_path = current_dir / REQUIREMENTS_FILE
    manage_py_path = current_dir / MANAGE_PY_FILE
    build_exe_path = current_dir / BUILD_EXE
    download_path = current_dir / DOWNLOADS_DIR
    exe_generator_path= current_dir / EXE_GENERATOR_FILE
    seed_all= SEED_ALL
    manage_command= MANAGE_COMMAND

    # Run setup steps sequentially
    perform_pre_flight_checks(requirements_path, wheels_path)
    create_virtual_environment(venv_path)
    venv_python, pip_command_base = get_venv_executables(venv_path)
    # upgrade_pip(pip_command_base)
    install_build_dependencies(pip_command_base, wheels_path)
    install_requirements_from_wheels(pip_command_base, wheels_path, requirements_path)
    create_downloads_dir(download_path)
    run_django_migrations(venv_python, manage_py_path)
    run_seeding_function(venv_python,manage_command,seed_all)
    run_build_exe(venv_python, build_exe_path,exe_generator_path)
    print_completion_message()

if __name__ == "__main__":
    main()

