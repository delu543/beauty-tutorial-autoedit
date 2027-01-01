"""Keep original stills intact. Convert HEIF in display orientation, apply embedded ICC."""

import io

from PIL import Image, ImageCms, ImageOps

from .paths import require, sha


def convert(source, dest):
    import pillow_heif

    pillow_heif.register_heif_opener()
    with Image.open(source) as f:
        require(f.format in ("HEIF", "AVIF"), "Unsupported HEIF image")
        converted = ImageOps.exif_transpose(f)
        rgb = converted.convert("RGB")
        profile = f.info.get("icc_profile")
        if profile:
            try:
                rgb = ImageCms.profileToProfile(
                    rgb,
                    ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                    ImageCms.createProfile("sRGB"),
                    outputMode="RGB",
                )
            except ImageCms.PyCMSError as exc:
                raise ValueError("HEIF ICC profile needs review") from exc
        # Do not copy GPS or private EXIF into the working still.
        rgb.info.clear()
        rgb.save(dest, "PNG")
        return dict(
            source=source.name,
            working_file=dest.name,
            sha256=sha(dest),
            icc="sRGB conversion" if profile else "unverified",
            verify_color=True,
            frames=getattr(f, "n_frames", 1),
        )
