"""
Module contenant la classe CeleneParser pour le parsing et téléchargement depuis Celene
"""

import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

from .auth import CASAuth, REQUEST_TIMEOUT
from .models import Classes, Course, FileEntry
from .utils import CELENE_URL, cas_service_url, filename_from_headers, logger, query_id

DOWNLOAD_CHUNK = 1024 * 1024


class CeleneParser:
    """Classe principale pour parser et télécharger depuis Celene"""
    
    def __init__(self, courses: List[Classes], root_dir: str, base_url: str = CELENE_URL):
        """
        Initialise le parser Celene
        
        Args:
            courses: Liste des cours à traiter
            root_dir: Répertoire racine pour les téléchargements
            base_url: Adresse de Celene
        """
        self.credentials: Optional[Tuple[str, str]] = None
        self.cas_auth: Optional[CASAuth] = None
        self.logged_in = False
        self.courses = courses
        self.files: Dict[str, List[FileEntry]] = {}
        self.celene_endpoint = base_url.rstrip("/")
        self.root_dir = Path(root_dir)
    
    def get_class_url(self, c_id: str) -> str:
        """Obtient l'URL d'un cours"""
        return f"{self.celene_endpoint}/course/view.php?id={c_id}"
    
    def get_folder_download_link(self, id_: int) -> str:
        """Obtient l'URL de téléchargement d'un dossier"""
        return f"{self.celene_endpoint}/mod/folder/download_folder.php?id={id_}"
    
    def set_credentials(self, credentials: Tuple[str, str]):
        """Définit les credentials"""
        self.credentials = credentials
    
    def clear_credentials(self):
        """Efface les credentials"""
        self.credentials = None
    
    def set_cas(self, cas: CASAuth):
        """Définit l'objet CASAuth"""
        self.cas_auth = cas
    
    def add_file_to_downloaded_files(self, entry: FileEntry, c_id: str):
        """Ajoute un fichier aux fichiers téléchargés"""
        self.files.setdefault(c_id, []).append(entry)
    
    # --- Session ------------------------------------------------------------
    
    def _ensure_cas(self) -> CASAuth:
        if not self.cas_auth:
            self.cas_auth = CASAuth({"Celene": cas_service_url(self.celene_endpoint)})
        return self.cas_auth
    
    def login_to_celene(self) -> bool:
        """Connexion à Celene"""
        if not self.credentials:
            raise Exception("Credentials didn't exist at the time of creation")
        
        cas = self._ensure_cas()
        self.logged_in = cas.login_to_cas(*self.credentials, "Celene") == 1
        if self.logged_in:
            cas.session_date = datetime.now()
            self.save_celene_session()
        return self.logged_in
    
    def save_celene_session(self) -> bool:
        """Sauvegarde la session"""
        return self._ensure_cas().save_cas_session([
            ("MoodleSession", "moodleSession"),
            ("MOODLEID1_", "moodleID")
        ])
    
    def load_celene_session(self) -> bool:
        """Charge la session"""
        self.logged_in = self._ensure_cas().load_cas_session([
            ("moodleID", "MOODLEID1_", f"{self.celene_endpoint}/"),
            ("moodleSession", "MoodleSession", self.celene_endpoint)
        ])
        return self.logged_in
    
    def _get(self, url: str, stream: bool = False) -> requests.Response:
        """GET authentifié, avec une seconde tentative en cas d'erreur réseau"""
        if not self.logged_in and not self.login_to_celene():
            raise ConnectionError("Login to Celene failed")
        
        request = dict(headers=self.cas_auth.headers, stream=stream, timeout=REQUEST_TIMEOUT)
        logger(f"GET {url}")
        try:
            response = self.cas_auth.session.get(url, **request)
        except requests.exceptions.RequestException as e:
            logger(f"Retrying after: {e}")
            response = self.cas_auth.session.get(url, **request)
        response.raise_for_status()
        return response
    
    # --- Cours et ressources ------------------------------------------------
    
    def get_class_data(self, c_id: str) -> List[Course]:
        """Récupère les ressources d'un cours"""
        soup = BeautifulSoup(self._get(self.get_class_url(c_id)).text, 'html.parser')
        downloaded = {entry.entry_name: entry for entry in self.files.get(c_id, [])}
        
        courses = []
        for topic, element in self._iter_activities(soup):
            course = Course.construct_from_celene_info(element, parent=topic)
            if not course:
                continue
            
            entry = downloaded.get(course.name)
            course.downloaded = entry is not None
            course.associated_file = entry
            
            if course.type == "Dossier" and entry and entry.children:
                # Le dossier est déjà téléchargé : exposer ses fichiers
                for child in entry.children:
                    sub_course = Course.construct_from_file_info(child, topic=topic, parent_folder=course.name)
                    sub_course.set_file(child)
                    courses.append(sub_course)
            else:
                courses.append(course)
        
        return courses
    
    @staticmethod
    def _iter_activities(soup: BeautifulSoup):
        """Itère sur (titre de section, élément <li>) d'une page de cours"""
        topics = soup.find("ul", class_="topics")
        for section in topics.find_all("li", recursive=False) if topics else []:
            title = section.find(["h3", "h4"], class_="sectionname")
            topic = title.get_text(strip=True) if title else None
            activities = section.find("ul", class_="section")
            for element in activities.find_all("li", recursive=False) if activities else []:
                yield topic, element
    
    def get_user_joined_classes(self) -> List[Classes]:
        """Récupère les cours rejoints par l'utilisateur"""
        response = self._get(f"{self.celene_endpoint}/user/profile.php?showallcourses=1")
        soup = BeautifulSoup(response.text, 'html.parser')
        
        profile = next(
            (node for node in soup.find_all("li", class_="contentnode")
             if node.find("dt", string="Profils de cours")),
            None
        )
        if not profile:
            logger("Course list not found on the profile page")
            return []
        
        classes = (Classes.construct_from_celene_info(li) for li in profile.find_all("li"))
        return [c for c in classes if c]
    
    # --- Téléchargement -----------------------------------------------------
    
    def _save(self, link: str, save_path: str) -> Optional[Path]:
        """Enregistre la pièce jointe servie par `link` ; None si ce n'est pas un fichier"""
        with self._get(link, stream=True) as response:
            filename = filename_from_headers(response.headers)
            if not filename:
                logger("No filename in response, not a downloadable file")
                return None
            
            path = self.root_dir / save_path / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            # Fichier temporaire : une coupure ne laisse pas de document tronqué
            partial = path.with_name(path.name + ".part")
            try:
                with open(partial, 'wb') as f:
                    for block in response.iter_content(DOWNLOAD_CHUNK):
                        f.write(block)
                partial.replace(path)
            finally:
                partial.unlink(missing_ok=True)
            return path
    
    def _download_file(self, link: str, save_path: str) -> str:
        """Télécharge un fichier disponible sur Celene"""
        path = self._save(link, save_path)
        return path.name if path else ""
    
    def _download_folder(self, link: str, save_path: str) -> str:
        """Télécharge un dossier disponible sur Celene et l'extrait automatiquement"""
        path = self._save(self.get_folder_download_link(query_id(link)), save_path)
        if not path:
            return ""
        if path.suffix.lower() != '.zip':
            return path.name
        
        target = path.with_suffix('')
        try:
            with zipfile.ZipFile(path) as archive:
                archive.extractall(target)
        except (zipfile.BadZipFile, OSError) as e:
            logger(f"Error extracting ZIP, keeping it as is: {e}")
            return path.name
        path.unlink()
        return target.name
    
    def download_element(self, link: str, elt_type: str, save_path: str) -> str:
        """
        Télécharge une ressource en fonction de son type
        
        Args:
            link: URL de la ressource
            elt_type: Type de l'élément ("Fichier" ou "Dossier")
            save_path: Chemin de sauvegarde, relatif à root_dir
            
        Returns:
            Nom du fichier ou dossier téléchargé, "" si la ressource n'est pas téléchargeable
        """
        download = {"Fichier": self._download_file, "Dossier": self._download_folder}.get(elt_type)
        return download(link, save_path) if download else ""
