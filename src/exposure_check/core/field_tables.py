"""What each metadata field gives away, field by field.

A field is here only when a format's specification or a program known to write
it says what it holds. Where it could name anyone or anything, it has a
category. A field that is not here is unknown, and the report says so.

A field with no category is known to be harmless: it describes how the picture
was exposed or how its pixels are stored.
"""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from exposure_check.core.file_read import GPS_POSITION, MetadataKind, PreviewPlace


class FileCategoryKey(StrEnum):
    """The kinds of detail that metadata can give away, in the order the report lists them."""

    POSITION = "position"
    PLACE = "place"
    PERSON = "person"
    CONTACT = "contact"
    SERIAL_NUMBER = "serial_number"
    DEVICE = "device"
    SOFTWARE = "software"
    TIME = "time"
    IDENTIFIER = "identifier"
    EDIT_HISTORY = "edit_history"
    FILE_NAME = "file_name"
    FREE_TEXT = "free_text"
    PREVIEW = "preview"


type _Table = dict[str, FileCategoryKey | None]
_K = FileCategoryKey


def _table(harmless: str, categories: Mapping[FileCategoryKey, str], *, prefix: str = "") -> _Table:
    """A table from names separated by spaces. A name given twice is a mistake here."""
    rows: list[tuple[str, FileCategoryKey | None]] = [(name, None) for name in harmless.split()]
    rows += [(name, key) for key, names in categories.items() for name in names.split()]
    table = {f"{prefix}{name}": key for name, key in rows}
    if len(table) != len(rows):
        message = f"A field is in the table twice (prefix {prefix!r})."
        raise ValueError(message)
    return table


_EXIF: Final = _table(
    # How the pixels are stored: TIFF 6.0 and its supplements.
    "NewSubfileType SubfileType ImageWidth ImageLength BitsPerSample Compression"
    " PhotometricInterpretation Thresholding CellWidth CellLength FillOrder StripOffsets"
    " Orientation SamplesPerPixel RowsPerStrip StripByteCounts MinSampleValue MaxSampleValue"
    " XResolution YResolution PlanarConfiguration FreeOffsets FreeByteCounts GrayResponseUnit"
    " GrayResponseCurve T4Options T6Options ResolutionUnit PageNumber TransferFunction Predictor"
    " WhitePoint PrimaryChromaticities ColorMap HalftoneHints TileWidth TileLength TileOffsets"
    " TileByteCounts InkSet NumberOfInks DotRange ExtraSamples SampleFormat SMinSampleValue"
    " SMaxSampleValue TransferRange JPEGTables JPEGProc JpegIFOffset JpegIFByteCount"
    " JpegRestartInterval JpegLosslessPredictors JpegPointTransforms JpegQTables JpegDCTables"
    " JpegACTables YCbCrCoefficients YCbCrSubSampling YCbCrPositioning ReferenceBlackWhite"
    # How the picture was exposed: EXIF 3.0.
    " ExposureTime FNumber ExposureProgram ISOSpeedRatings OECF SensitivityType"
    " StandardOutputSensitivity RecommendedExposureIndex ISOSpeed ISOSpeedLatitudeyyy"
    " ISOSpeedLatitudezzz ExifVersion ComponentsConfiguration CompressedBitsPerPixel"
    " ShutterSpeedValue ApertureValue BrightnessValue ExposureBiasValue MaxApertureValue"
    " SubjectDistance MeteringMode LightSource Flash FocalLength FlashPixVersion ColorSpace"
    " ExifImageWidth ExifImageHeight FlashEnergy SpatialFrequencyResponse FocalPlaneXResolution"
    " FocalPlaneYResolution FocalPlaneResolutionUnit SubjectLocation ExposureIndex SensingMethod"
    " FileSource SceneType CFAPattern CustomRendered ExposureMode WhiteBalance DigitalZoomRatio"
    " FocalLengthIn35mmFilm SceneCaptureType GainControl Contrast Saturation Sharpness"
    " SubjectDistanceRange LensSpecification CompositeImage CompositeImageCount Gamma"
    " SelfTimerMode Rating RatingPercent"
    # Interoperability.
    " InteropIndex InteropVersion RelatedImageFileFormat RelatedImageWidth RelatedImageLength"
    " RelatedImageHeight"
    # What the other GPS fields are measured in, and how good the fix was.
    " GPSVersionID GPSStatus GPSMeasureMode GPSDOP GPSSpeedRef GPSTrackRef GPSImgDirectionRef"
    " GPSDestBearingRef GPSDestDistanceRef GPSDifferential GPSHPositioningError",
    {
        _K.POSITION: "GPSLatitudeRef GPSLatitude GPSLongitudeRef GPSLongitude GPSAltitudeRef"
        " GPSAltitude GPSSatellites GPSSpeed GPSTrack GPSImgDirection GPSMapDatum"
        " GPSDestLatitudeRef GPSDestLatitude GPSDestLongitudeRef GPSDestLongitude GPSDestBearing"
        " GPSDestDistance GPSProcessingMethod GPSAreaInformation",
        # The weather, the depth and the angle can place a photo together with its time.
        _K.PLACE: "AmbientTemperature Humidity Pressure WaterDepth Acceleration"
        " CameraElevationAngle",
        _K.PERSON: "Artist Copyright XPAuthor CameraOwnerName Photographer ImageEditor",
        _K.SERIAL_NUMBER: "BodySerialNumber LensSerialNumber CameraSerialNumber",
        _K.DEVICE: "Make Model HostComputer TargetPrinter LensMake LensModel UniqueCameraModel"
        " LocalizedCameraModel",
        _K.SOFTWARE: "ProcessingSoftware Software CameraFirmware RAWDevelopingSoftware"
        " ImageEditingSoftware MetadataEditingSoftware PreviewApplicationName"
        " PreviewApplicationVersion",
        _K.TIME: "DateTime DateTimeOriginal DateTimeDigitized OffsetTime OffsetTimeOriginal"
        " OffsetTimeDigitized SubsecTime SubsecTimeOriginal SubsecTimeDigitized TimeZoneOffset"
        " GPSTimeStamp GPSDateStamp PreviewDateTime CompositeImageExposureTimes",
        _K.IDENTIFIER: "ImageUniqueID ImageNumber RawDataUniqueID RawImageDigest"
        " OriginalRawFileDigest",
        _K.EDIT_HISTORY: "ImageHistory",
        # DocumentName and ImageID are often a whole path.
        _K.FILE_NAME: "DocumentName ImageID RelatedSoundFile OriginalRawFileName",
        _K.FREE_TEXT: "ImageDescription PageName InkNames SpectralSensitivity UserComment"
        " SecurityClassification ImageTitle XPTitle XPComment XPKeywords XPSubject",
    },
)

# PNG's own keywords, and the three dates that ImageMagick writes.
_PNG_TEXT: Final[_Table] = {
    "Title": _K.FREE_TEXT,
    "Author": _K.PERSON,
    "Description": _K.FREE_TEXT,
    "Copyright": _K.PERSON,
    "Creation Time": _K.TIME,
    "Software": _K.SOFTWARE,
    "Disclaimer": _K.FREE_TEXT,
    "Warning": _K.FREE_TEXT,
    "Source": _K.DEVICE,
    "Comment": _K.FREE_TEXT,
    "Collection": _K.FREE_TEXT,
    "date:create": _K.TIME,
    "date:modify": _K.TIME,
    "date:timestamp": _K.TIME,
}

_XMP_TABLES: Final[tuple[_Table, ...]] = (
    # XMP repeats EXIF and TIFF under the same names, and adds a few of its own.
    {
        f"{prefix}:{name}": key
        for prefix in ("tiff", "exif", "exifEX")
        for name, key in _EXIF.items()
    },
    _table("", {_K.IDENTIFIER: "NativeDigest"}, prefix="tiff:"),
    _table(
        "PixelXDimension PixelYDimension FlashpixVersion Fired Return Mode Function RedEyeMode"
        " Columns Rows Values Settings",
        {_K.IDENTIFIER: "NativeDigest"},
        prefix="exif:",
    ),
    _table(
        "PhotographicSensitivity InteroperabilityIndex",
        {_K.PERSON: "OwnerName", _K.SERIAL_NUMBER: "SerialNumber"},
        prefix="exifEX:",
    ),
    _table(
        "LensInfo ApproximateFocusDistance FlashCompensation",
        {
            _K.PERSON: "OwnerName",
            _K.SERIAL_NUMBER: "SerialNumber LensSerialNumber",
            _K.DEVICE: "Lens LensID",
            _K.SOFTWARE: "Firmware",
            _K.IDENTIFIER: "ImageNumber",
        },
        prefix="aux:",
    ),
    _table(
        "format",
        {
            _K.PERSON: "creator contributor publisher rights",
            _K.PLACE: "coverage",
            _K.TIME: "date",
            _K.IDENTIFIER: "identifier source relation",
            _K.FREE_TEXT: "title description subject type language",
        },
        prefix="dc:",
    ),
    _table(
        "Rating",
        {
            _K.SOFTWARE: "CreatorTool",
            _K.TIME: "CreateDate ModifyDate MetadataDate",
            _K.IDENTIFIER: "Identifier",
            _K.FILE_NAME: "BaseURL",
            _K.FREE_TEXT: "Label Nickname Advisory",
        },
        prefix="xmp:",
    ),
    # The picture itself, xmpGImg:image, is read as a preview.
    _table("width height format", {}, prefix="xmpGImg:"),
    _table(
        "",
        {
            _K.IDENTIFIER: "DocumentID InstanceID OriginalDocumentID VersionID RenditionClass"
            " RenditionParams",
            _K.PERSON: "Manager",
            _K.FILE_NAME: "ManageTo ManageUI ManagerVariant SaveID LastURL",
        },
        prefix="xmpMM:",
    ),
    _table(
        "",
        {
            _K.SOFTWARE: "softwareAgent",
            _K.EDIT_HISTORY: "action changed parameters when instanceID",
        },
        prefix="stEvt:",
    ),
    _table(
        "",
        {
            _K.IDENTIFIER: "documentID instanceID originalDocumentID versionID renditionClass"
            " renditionParams fromPart toPart partMapping maskMarkers",
            _K.PERSON: "manager",
            _K.TIME: "lastModifyDate",
            _K.FILE_NAME: "filePath alternatePaths manageTo manageUI managerVariant",
        },
        prefix="stRef:",
    ),
    _table(
        "Marked",
        {_K.PERSON: "Owner", _K.CONTACT: "WebStatement Certificate", _K.FREE_TEXT: "UsageTerms"},
        prefix="xmpRights:",
    ),
    _table(
        "ColorMode Urgency",
        {
            _K.PERSON: "AuthorsPosition CaptionWriter Credit Source",
            _K.PLACE: "City State Country",
            _K.TIME: "DateCreated",
            # Often a monitor's own profile, by the monitor's name.
            _K.DEVICE: "ICCProfile",
            _K.IDENTIFIER: "TransmissionReference DocumentAncestors LegacyIPTCDigest"
            " EmbeddedXMPDigest",
            _K.EDIT_HISTORY: "History",
            _K.FILE_NAME: "SidecarForExtension",
            _K.FREE_TEXT: "Headline Instructions Category SupplementalCategories LayerName"
            " LayerText",
        },
        prefix="photoshop:",
    ),
    _table(
        "",
        {
            _K.PLACE: "Location CountryCode",
            _K.CONTACT: "CiAdrExtadr CiAdrCity CiAdrRegion CiAdrPcode CiAdrCtry CiTelWork"
            " CiEmailWork CiUrlWork",
            _K.FREE_TEXT: "IntellectualGenre Scene SubjectCode AltTextAccessibility"
            " ExtDescrAccessibility",
        },
        prefix="Iptc4xmpCore:",
    ),
    _table(
        "MaxAvailWidth MaxAvailHeight rbShape rbUnit rbX rbY rbW rbH rbRx",
        {
            _K.PERSON: "PersonInImage PersonName PersonId PersonDescription PersonCharacteristic"
            " OrganisationInImageName OrganisationInImageCode ModelAge AddlModelInfo AOCreator"
            " AOCreatorId AOCopyrightNotice AOCurrentCopyrightOwnerName"
            " AOCurrentCopyrightOwnerId AOCurrentLicensorName AOCurrentLicensorId Name Identifier"
            " Role RName",
            _K.PLACE: "LocationName LocationId City ProvinceState CountryName CountryCode"
            " WorldRegion Sublocation",
            _K.TIME: "IPTCLastEdited AODateCreated AOCircaDateCreated",
            _K.IDENTIFIER: "DigImageGUID RegItemId RegOrgId RegEntryRole EventId EventID AOSource"
            " AOSourceInvNo AOSourceInvURL RId",
            _K.FREE_TEXT: "Event DigitalSourceType DigitalSourcefileType Genre Keywords CvId"
            " CvTermId CvTermName CvTermRefinedAbout AOTitle AOContentDescription"
            " AOContributionDescription AOPhysicalDescription AOStylePeriod",
        },
        prefix="Iptc4xmpExt:",
    ),
    _table(
        "Version MinorModelAgeDisclosure ModelReleaseStatus PropertyReleaseStatus",
        {
            _K.PERSON: "ImageCreatorName ImageCreatorID CopyrightOwnerName CopyrightOwnerID"
            " LicensorName LicensorID ImageSupplierName ImageSupplierID EndUserName EndUserID"
            " LicenseeName LicenseeID CreditLineRequired",
            _K.CONTACT: "LicensorStreetAddress LicensorExtendedAddress LicensorCity"
            " LicensorRegion LicensorPostalCode LicensorCountry LicensorTelephoneType1"
            " LicensorTelephone1 LicensorTelephoneType2 LicensorTelephone2 LicensorEmail"
            " LicensorURL",
            _K.IDENTIFIER: "ImageCreatorImageID CopyrightOwnerImageID LicensorImageID"
            " ImageSupplierImageID LicenseeImageID LicenseID ModelReleaseID PropertyReleaseID",
            _K.TIME: "LicenseStartDate LicenseEndDate LicensorTransactionDate"
            " LicenseTransactionDate",
            _K.FILE_NAME: "ImageFileNameAsDelivered",
            _K.FREE_TEXT: "CopyrightStatus CopyrightRegistrationNumber OtherConstraints"
            " OtherLicenseInfo OtherLicenseDocuments OtherLicenseRequirements"
            " OtherImageInfo LicenseeProjectReference LicenseeImageNotes",
        },
        prefix="plus:",
    ),
    _table(
        "FocusUsage",
        {_K.PERSON: "Name Type", _K.FREE_TEXT: "Description BarCodeValue"},
        prefix="mwg-rs:",
    ),
    _table("w h unit", {}, prefix="stDim:"),
    _table("x y w h d unit", {}, prefix="stArea:"),
    # Lightroom's collections and keywords, which can name anyone.
    _table("", {_K.FREE_TEXT: "hierarchicalSubject weightedFlatSubject"}, prefix="lr:"),
    # The settings of Camera Raw are numbers, but some of its fields are names.
    _table(
        "",
        {
            _K.PERSON: "Copyright",
            _K.CONTACT: "ContactInfo",
            _K.DEVICE: "CameraModelRestriction CameraProfile LensProfileName",
            _K.IDENTIFIER: "UUID CorrectionSyncID MaskSyncID",
            _K.FILE_NAME: "RawFileName Filename LensProfileFilename",
            _K.FREE_TEXT: "Name ShortName SortName Group Cluster Description LookName"
            " CorrectionName MaskName ToneCurveName ToneCurveName2012",
        },
        prefix="crs:",
    ),
    {
        "x:xmptk": _K.SOFTWARE,
        # The document the properties are about, by an identifier.
        "rdf:about": _K.IDENTIFIER,
        "xml:lang": _K.FREE_TEXT,
        # A checksum of the XMP that is split over several segments, listed as not checked.
        "xmpNote:HasExtendedXMP": None,
        "comment": _K.FREE_TEXT,
    },
)

# Namespaces whose fields are settings, so one that is not in the table is
# harmless. Every other namespace has to list its fields one by one.
SETTINGS_PREFIXES: Final = ("crs:",)


def _joined(tables: Iterable[_Table]) -> _Table:
    joined: _Table = {}
    for table in tables:
        joined |= table
    return joined


FIELDS: Final[Mapping[MetadataKind, Mapping[str, FileCategoryKey | None]]] = MappingProxyType(
    {
        MetadataKind.EXIF: MappingProxyType(_EXIF),
        MetadataKind.GPS: MappingProxyType({GPS_POSITION: _K.POSITION}),
        MetadataKind.XMP: MappingProxyType(_joined(_XMP_TABLES)),
        MetadataKind.PNG_TEXT: MappingProxyType(_PNG_TEXT),
        MetadataKind.JPEG: MappingProxyType({"comment": _K.FREE_TEXT}),
        MetadataKind.PNG: MappingProxyType({"tIME": _K.TIME}),
        # No field: a chunk we do not read ourselves is unknown.
        MetadataKind.WEBP: MappingProxyType({}),
        MetadataKind.PREVIEW: MappingProxyType(dict.fromkeys(PreviewPlace, _K.PREVIEW)),
    }
)
