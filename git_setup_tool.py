import os
import subprocess
import shutil
GIT_PATH = '/usr/bin/git'

# --- NOVO: Funkcija za inicijalizaciju ---
def initialize_git_repository(remote_url, initial_commit_message):
    """
    Inicijalizira Git, kreira .gitignore i radi prvi push.
    Pretpostavlja da je Git instaliran i SSH ključ postavljen.
    """
    project_root = os.getcwd() # Pretpostavka da se skripta pokreće iz root-a
    messages = []
    
    try:
        # 1. Inicijalizacija
        if not os.path.exists(os.path.join(project_root, '.git')):
            subprocess.run("git init", shell=True, check=True, cwd=project_root)
            messages.append("1. Git repozitorij uspješno inicijaliziran.")
        else:
            messages.append("1. Git repozitorij je već inicijaliziran (Preskačem).")

        # 2. Kreiranje/Ažuriranje .gitignore (Ovaj dio može biti napisan direktno u Pythonu)
        gitignore_content = """
/venv
__pycache__/
*.pyc
/backups/
.env
"""
        with open(os.path.join(project_root, '.gitignore'), 'w') as f:
            f.write(gitignore_content.strip())
        messages.append("2. Datoteka .gitignore kreirana/ažurirana.")

        # 3. Dodavanje udaljenog repozitorija
        subprocess.run(f"git remote add origin {remote_url}", shell=True, check=False, cwd=project_root)
        messages.append(f"3. Udaljeni repozitorij ({remote_url}) dodan.")
        
        # 4. Prvi Commit i Push
        subprocess.run("git add .", shell=True, check=True, cwd=project_root)
        subprocess.run(f'git commit -m "{initial_commit_message}"', shell=True, check=True, cwd=project_root)
        subprocess.run("git branch -M master", shell=True, check=True, cwd=project_root)
        
        push_result = subprocess.run("git push -u origin master", shell=True, check=False, cwd=project_root, capture_output=True, text=True)
        
        if push_result.returncode == 0:
            messages.append("4. **USPJEH**: Prvi commit i push uspješno završeni!")
            return True, messages
        else:
            messages.append(f"4. **UPOZORENJE**: Commit je uspješan, ali push nije. Provjerite SSH ključ na GitHubu. Greška: {push_result.stderr[:100]}...")
            return False, messages

    except subprocess.CalledProcessError as e:
        messages.append(f"KRITIČNA GREŠKA: Sistemska naredba nije uspjela. {e}")
        return False, messages
    except Exception as e:
        messages.append(f"OPĆA GREŠKA: {e}")
        return False, messages
