import argparse
import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path

from lambda_weather_air_archiver.gios import get_gios_data
from lambda_weather_air_archiver.imgw import get_imgw_data
from lambda_weather_air_archiver.openmeteo import get_open_meteo_data
from lambda_weather_air_archiver.utils import Snapshot, save_to_local, save_to_s3

logger = logging.getLogger(__name__)
logging.getLogger("lambda_weather_air_archiver").setLevel(logging.INFO)

def run(sources: list[str], city: str, latitude: float, longitude: float, save: Callable[[Snapshot], None]) -> None:
    if "imgw" in sources:
        try:
            save(get_imgw_data(city))
        except Exception:
            logger.critical("Fetching or saving IMGW data failed", exc_info=True)

    if "gios" in sources:
        try:
            save(get_gios_data(city))
        except Exception:
            logger.critical("Fetching or saving GIOS data failed", exc_info=True)

    if "openmeteo" in sources:
        try:
            save(get_open_meteo_data(latitude, longitude))
        except Exception:
            logger.critical("Fetching or saving OpenMeteo data failed", exc_info=True)

def main() -> None:
    parser = argparse.ArgumentParser(description="Get data from weather or air quality stations and save them to S3 or a local folder")

    parser.add_argument("-i", "--imgw", action="store_true", help="get data from IMGW stations")
    parser.add_argument("-g", "--gios", action="store_true", help="get data from GIOS stations")
    parser.add_argument("-o", "--openmeteo", action="store_true", help="get data from OpenMeteo stations")
    parser.add_argument("--city", nargs="?", default="Wrocław", help="city for which to gather data")
    parser.add_argument("--latitude", type=float, default=51.107885, help="latitude for OpenMeteo data")
    parser.add_argument("--longitude",type=float, default=17.038538, help="longitude for OpenMeteo data")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--bucket", help="S3 bucket to upload data to")
    output.add_argument("--local-dir", type=Path, help="local folder to save data to, no AWS needed")
    parser.add_argument("--debug", action="store_true", help="show debug logs")

    args = parser.parse_args()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.debug:
        logging.getLogger("lambda_weather_air_archiver").setLevel(logging.DEBUG)

    picked = {"imgw": args.imgw, "gios": args.gios, "openmeteo": args.openmeteo}
    sources = [source for source, is_picked in picked.items() if is_picked]
    if not sources:
        logger.error("Please pick at least one of the services, -i or --imgw for IMGW, -g or --gios for GIOS and -o or --openmeteo for OpenMeteo")
        return

    if args.local_dir:
        save = partial(save_to_local, root=args.local_dir)
    else:
        save = partial(save_to_s3, bucket=args.bucket)
    run(sources, args.city, args.latitude, args.longitude, save)

def lambda_handler(event: dict, context: object) -> None:
    run(
        sources=event["sources"],
        city=event.get("city", "Wrocław"),
        latitude=event.get("latitude", 51.107885),
        longitude=event.get("longitude", 17.038538),
        save=partial(save_to_s3, bucket=event["bucket"]),
    )

if __name__ == "__main__":
    main()

