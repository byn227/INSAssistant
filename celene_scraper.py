"""Télécharge les documents de cours depuis Celene."""

import argparse
import configparser
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from Celene_parser import CELENE_URL, CeleneParser, Classes, Course, FileEntry, sanitize_filename, set_debug
from insa_assistant.console import use_utf8
from insa_assistant.json_store import write_json

log = logging.getLogger("celene_scraper")


def setup_logging(debug: bool, log_file: Path = Path("Logs/scraper.log")) -> None:
    """Journalise dans la console et dans un fichier."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    for handler in (logging.StreamHandler(sys.stdout), logging.FileHandler(log_file, encoding="utf-8")):
        handler.setFormatter(formatter)
        log.addHandler(handler)
    log.setLevel(logging.DEBUG if debug else logging.INFO)
    set_debug(debug)


class CeleneScraperConfig:
    """Configuration lue dans la section [scraper] de celene.conf"""

    def __init__(self, config_file: str = "celene.conf"):
        # Sans interpolation, un "%" dans le mot de passe est lu tel quel
        parser = configparser.ConfigParser(interpolation=None)
        if not parser.read(config_file, encoding="utf-8"):
            raise FileNotFoundError(f"Configuration file not found: {config_file}")

        self.user = parser.get('scraper', 'user', fallback=None)
        self.pwd = parser.get('scraper', 'pwd', fallback=None)
        self.root_dir = Path(parser.get('scraper', 'root_dir', fallback="Data"))
        self.base_url = parser.get('scraper', 'base_url', fallback=CELENE_URL).rstrip("/")

        if not self.user or not self.pwd:
            raise ValueError("User and password must be set in the configuration file.")
        if not self.base_url.startswith("https://"):
            raise ValueError(f"base_url must start with https:// (e.g. {CELENE_URL}), got '{self.base_url}'")

    def __str__(self):
        return (f"  User: {self.user}\n"
                f"  Root Directory: {self.root_dir.resolve()}\n"
                f"  Base URL: {self.base_url}")


class CeleneScraper:
    """Télécharge les ressources des cours, en sautant celles déjà présentes sur le disque.

    Le cache associe, pour chaque cours, le lien d'une ressource au fichier téléchargé.
    """

    def __init__(self, config: CeleneScraperConfig, use_cache: bool = True, open_links: bool = False):
        self.config = config
        self.use_cache = use_cache
        self.open_links = open_links
        self.cache_file = config.root_dir / ".celene_cache.json"
        self.parser = CeleneParser([], root_dir=str(config.root_dir), base_url=config.base_url)
        self.parser.set_credentials((config.user, config.pwd))

    # --- Cache --------------------------------------------------------------

    def load_cache(self) -> Dict[str, Any]:
        if not self.use_cache or not self.cache_file.exists():
            return {}
        try:
            return json.loads(self.cache_file.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            log.error(f"Unreadable cache, ignoring it: {e}")
            return {}

    def save_cache(self, cache: Dict[str, Any]) -> None:
        if self.use_cache:
            write_json(self.cache_file, cache)

    # --- Celene -------------------------------------------------------------

    def connect(self) -> None:
        """Reprend une session existante ou se connecte ; lève ConnectionError sinon."""
        if not self.parser.load_celene_session() and not self.parser.login_to_celene():
            raise ConnectionError("Login to Celene failed. Check your credentials (use --debug for details).")
        log.info("Connected to Celene.")

    def scrape_course(self, course: Classes, cache: Dict[str, Any]) -> None:
        """Télécharge les nouvelles ressources d'un cours et met à jour le cache."""
        log.info(f"Scraping course: '{course.name}' (ID: {course.celene_id})")
        directory = sanitize_filename(course.name)
        files = cache.get(course.celene_id, {}).get('files', {})

        try:
            resources = self.parser.get_class_data(course.celene_id)
        except Exception as e:
            log.error(f"  Error reading course '{course.name}': {e}", exc_info=log.isEnabledFor(logging.DEBUG))
            return

        downloaded = 0
        for resource in resources:
            filename = files.get(resource.link)
            if filename and (self.config.root_dir / directory / filename).exists():
                log.debug(f"    Already downloaded: '{resource.name}'")
            elif filename := self._download(resource, directory):
                if filename in files.values() and files.get(resource.link) != filename:
                    log.warning(f"    '{filename}' overwrote a file of the same name from another resource")
                files[resource.link] = filename
                downloaded += 1

        log.info(f"  {len(resources)} resources, {downloaded} downloaded.")
        cache[course.celene_id] = {
            'name': course.name,
            'last_scrape': datetime.now().isoformat(),
            'resource_count': len(resources),
            'files': files,
        }

    def _download(self, resource: Course, directory: str) -> str:
        """Télécharge une ressource ; renvoie le nom du fichier, "" si rien n'a été téléchargé."""
        if resource.type == "URL":
            log.info(f"    🔗 Link: '{resource.name}' {resource.link}")
            if self.open_links:
                FileEntry.open_link(resource.link)
            return ""
        try:
            filename = self.parser.download_element(resource.link, resource.type, directory)
        except Exception as e:
            log.error(f"    ✗ '{resource.name}': {e}", exc_info=log.isEnabledFor(logging.DEBUG))
            return ""
        if filename:
            log.info(f"    ✓ '{resource.name}' → {filename}")
        else:
            log.warning(f"    ✗ Not downloadable: '{resource.name}' (type: {resource.type})")
        return filename

    # --- Commandes ----------------------------------------------------------

    def scrape_all(self) -> None:
        """Scrape tous les cours de l'utilisateur"""
        self.connect()
        courses = self.parser.get_user_joined_classes()
        if not courses:
            log.warning("No courses found.")
        self._scrape(courses)

    def scrape_specific_course(self, course_id: str) -> None:
        """Scrape un cours par son ID, même s'il n'est pas dans la liste de l'utilisateur"""
        self.connect()
        course = next((c for c in self.parser.get_user_joined_classes() if c.celene_id == course_id), None)
        if not course:
            log.warning(f"Course {course_id} is not in your course list, trying anyway.")
            course = Classes(f"Course_{course_id}", course_id)
        self._scrape([course])

    def _scrape(self, courses: List[Classes]) -> None:
        cache = self.load_cache()
        for i, course in enumerate(courses, 1):
            log.info(f"[{i}/{len(courses)}]")
            self.scrape_course(course, cache)
            self.save_cache(cache)  # après chaque cours, pour survivre à une interruption
        log.info("Scraping completed.")

    def list_courses(self) -> None:
        """Affiche les cours de l'utilisateur"""
        self.connect()
        courses = self.parser.get_user_joined_classes()
        print(f"Found {len(courses)} courses for user '{self.config.user}':")
        for i, course in enumerate(courses, 1):
            print(f"{i}. {course.name}\n   ID: {course.celene_id}")

    def show_stats(self) -> None:
        """Affiche les statistiques du cache"""
        cache = self.load_cache()
        print(f"Root download directory: {self.config.root_dir.resolve()}")
        print(f"Number of cached courses: {len(cache)}")
        for course_id, data in cache.items():
            print(f"  - '{data.get('name', 'Unknown')}' (ID: {course_id})\n"
                  f"    Last scraped: {data.get('last_scrape') or 'Never'}\n"
                  f"    Resources: {data.get('resource_count', 0)}, downloaded: {len(data.get('files', {}))}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Celene Scraper - download course materials from Celene")
    parser.add_argument('-c', '--config', default='celene.conf',
                        help='Path to the configuration file (default: %(default)s)')
    parser.add_argument('--no-cache', action='store_true',
                        help='Ignore the cache: re-download every resource, including updated ones')
    parser.add_argument('--open-links', action='store_true', help='Open URL resources in the browser')
    parser.add_argument('--debug', action='store_true', help='Show detailed logs and tracebacks')

    commands = parser.add_subparsers(dest='command')
    commands.add_parser('scrape', help='Scrape all your courses (default command)')
    one_course = commands.add_parser('scrape-course', help='Scrape a specific course')
    one_course.add_argument('course_id', help='Numerical Celene ID of the course (e.g. "12345")')
    commands.add_parser('list', help='List your courses with their IDs')
    commands.add_parser('stats', help='Show statistics from the cache')
    args = parser.parse_args()

    use_utf8()
    setup_logging(args.debug)

    try:
        config = CeleneScraperConfig(args.config)
        print(f"--- Celene Scraper Configuration ---\n{config}\n{'-' * 36}")
        scraper = CeleneScraper(config, use_cache=not args.no_cache, open_links=args.open_links)

        if args.command == 'scrape-course':
            scraper.scrape_specific_course(args.course_id)
        elif args.command == 'list':
            scraper.list_courses()
        elif args.command == 'stats':
            scraper.show_stats()
        else:
            scraper.scrape_all()
    except KeyboardInterrupt:
        print("\nScraping interrupted by user.", file=sys.stderr)
        return 130
    except Exception as e:
        log.error(e, exc_info=args.debug)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
