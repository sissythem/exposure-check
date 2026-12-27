"""What each metadata field gives away, field by field.

A field is here only when a format's specification or a program known to write
it says what it holds. Where it could name anyone or anything, it has a
category. A field that is not here is unknown, and the report says so.

A field with no category is known to be harmless: it describes how the picture
was exposed or edited, or how its pixels are stored. That holds only for the
kind of value it is for, which `SETTING_WORDS` and `DATA_FIELDS` describe.
"""

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Final

from exposure_check.core.camera_raw_table import CAMERA_RAW
from exposure_check.core.field_table import FieldTable, FileCategoryKey, table, words
from exposure_check.core.file_read import GPS_POSITION, MetadataKind, PreviewPlace
from exposure_check.core.office_fields import OFFICE_FIELDS

_K = FileCategoryKey

_EXIF: Final = table(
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
    " SubjectDistanceRange LensSpecification CompositeImage CompositeImageCount"
    " CompositeImageExposureTimes Gamma SelfTimerMode Rating RatingPercent"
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
        " GPSTimeStamp GPSDateStamp PreviewDateTime",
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
_PNG_TEXT: Final[FieldTable] = {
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

_XMP_TABLES: Final[tuple[FieldTable, ...]] = (
    # XMP repeats EXIF and TIFF under the same names, and adds a few of its own.
    {
        f"{prefix}:{name}": key
        for prefix in ("tiff", "exif", "exifEX")
        for name, key in _EXIF.items()
    },
    table("", {_K.IDENTIFIER: "NativeDigest"}, prefix="tiff:"),
    table(
        "PixelXDimension PixelYDimension FlashpixVersion Fired Return Mode Function RedEyeMode"
        " Columns Rows Values Settings",
        {_K.IDENTIFIER: "NativeDigest"},
        prefix="exif:",
    ),
    table(
        "PhotographicSensitivity InteroperabilityIndex",
        {_K.PERSON: "OwnerName", _K.SERIAL_NUMBER: "SerialNumber"},
        prefix="exifEX:",
    ),
    table(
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
    table(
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
    table(
        "Rating Thumbnails",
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
    table("width height format image", {}, prefix="xmpGImg:"),
    table(
        "History Versions Ingredients Pantry ManagedFrom RenditionOf Manifest",
        {
            _K.IDENTIFIER: "DocumentID InstanceID OriginalDocumentID VersionID RenditionClass"
            " RenditionParams SaveID",
            _K.PERSON: "Manager",
            # A structure, but darktable writes the name of the raw file.
            _K.FILE_NAME: "ManageTo ManageUI ManagerVariant LastURL DerivedFrom",
        },
        prefix="xmpMM:",
    ),
    table(
        "",
        {
            _K.SOFTWARE: "softwareAgent",
            _K.EDIT_HISTORY: "action changed parameters when instanceID",
        },
        prefix="stEvt:",
    ),
    table(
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
    table(
        "Marked",
        {_K.PERSON: "Owner", _K.CONTACT: "WebStatement Certificate", _K.FREE_TEXT: "UsageTerms"},
        prefix="xmpRights:",
    ),
    table(
        "ColorMode Urgency TextLayers",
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
    table(
        "CreatorContactInfo",
        {
            _K.PLACE: "Location CountryCode",
            _K.CONTACT: "CiAdrExtadr CiAdrCity CiAdrRegion CiAdrPcode CiAdrCtry CiTelWork"
            " CiEmailWork CiUrlWork",
            _K.FREE_TEXT: "IntellectualGenre Scene SubjectCode AltTextAccessibility"
            " ExtDescrAccessibility",
        },
        prefix="Iptc4xmpCore:",
    ),
    table(
        "MaxAvailWidth MaxAvailHeight rbShape rbUnit rbX rbY rbW rbH rbRx rbVertices"
        " AboutCvTerm ArtworkOrObject ImageRegion LocationCreated LocationShown"
        " PersonInImageWDetails RegionBoundary RegistryId",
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
    table(
        "Version MinorModelAgeDisclosure ModelReleaseStatus PropertyReleaseStatus"
        " CreditLineRequired ImageCreator CopyrightOwner Licensor ImageSupplier EndUser Licensee",
        {
            _K.PERSON: "ImageCreatorName ImageCreatorID CopyrightOwnerName CopyrightOwnerID"
            " LicensorName LicensorID ImageSupplierName ImageSupplierID EndUserName EndUserID"
            " LicenseeName LicenseeID",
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
    table(
        "FocusUsage Type Regions RegionList AppliedToDimensions Area",
        {_K.PERSON: "Name", _K.FREE_TEXT: "Description BarCodeValue"},
        prefix="mwg-rs:",
    ),
    table("w h unit", {}, prefix="stDim:"),
    table("x y w h d unit", {}, prefix="stArea:"),
    # Lightroom's collections and keywords, which can name anyone.
    table("", {_K.FREE_TEXT: "hierarchicalSubject weightedFlatSubject"}, prefix="lr:"),
    CAMERA_RAW,
    {
        "x:xmptk": _K.SOFTWARE,
        # The document the properties are about, by an identifier.
        "rdf:about": _K.IDENTIFIER,
        "rdf:parseType": None,
        # RDF allows any address here, though XMP has no use for it.
        "rdf:datatype": _K.FREE_TEXT,
        # The elements around all the others.
        "rdf:RDF": None,
        "x:xmpmeta": None,
        "xml:lang": _K.FREE_TEXT,
        # A checksum of the XMP that is split over several segments, listed as not checked.
        "xmpNote:HasExtendedXMP": None,
        "comment": _K.FREE_TEXT,
    },
)


def _joined(tables: Iterable[FieldTable]) -> FieldTable:
    joined: FieldTable = {}
    for one in tables:
        joined |= one
    return joined


FIELDS: Final[Mapping[MetadataKind, Mapping[str, FileCategoryKey | None]]] = MappingProxyType(
    {
        MetadataKind.EXIF: MappingProxyType(_EXIF),
        MetadataKind.GPS: MappingProxyType({GPS_POSITION: _K.POSITION}),
        MetadataKind.XMP: MappingProxyType(_joined(_XMP_TABLES)),
        MetadataKind.PNG_TEXT: MappingProxyType(_PNG_TEXT),
        MetadataKind.JPEG: MappingProxyType({"comment": _K.FREE_TEXT}),
        MetadataKind.PNG: MappingProxyType(
            # The language of a text, as in xml:lang.
            {"tIME": _K.TIME, "iTXt/language": _K.FREE_TEXT}
        ),
        # No field: a chunk we do not read ourselves is unknown.
        MetadataKind.WEBP: MappingProxyType({}),
        MetadataKind.PREVIEW: MappingProxyType(dict.fromkeys(PreviewPlace, _K.PREVIEW)),
        **{kind: MappingProxyType(fields) for kind, fields in OFFICE_FIELDS.items()},
    }
)


# Every word a harmless field may hold, in lower case, next to numbers. A text
# with any other word is not the setting the field is for.
SETTING_WORDS: Final = words(
    # EXIF's one-letter codes, and the names of its interoperability rules.
    "a k m n r t v exif ver thm"
    # XMP's truth values, RDF's notation, units, and the types of file.
    " true false resource literal collection inch inches cm mm pixel pixels normalized"
    " image application jpeg jpg png tiff webp gif bmp heic heif avif x dng adobe photoshop vnd"
    # Camera Raw: white balances, curves, and the kinds of mask and retouching.
    " as shot auto automatic custom daylight cloudy shade tungsten fluorescent flash"
    " linear medium strong contrast on off lensdefaults"
    " correction mask circulargradient gradient paint d gaussian"
    " heal clone sourceautocomputed sourcesetexplicitly sourceinvalid"
    " centerx centery radius sourcestate sourcex sourcey spottype"
    # Regions: their kinds, and what the focus was used for.
    " face pet focus barcode evaluatedused evaluatednotused notevaluatednotused"
    " rectangle circle polygon relative"
    # PLUS writes its answers as addresses in a vocabulary of codes.
    " http ns useplus org ldf vocab ag mr pr cr non nap umr lmr npr upr lpr"
    " nrq cop cai coc cad ccr unk u"
)

# Harmless fields whose value can be data, or a list too long to show. Any other
# is given as data only when it is a few bytes, such as a code.
DATA_FIELDS: Final = words(
    "BitsPerSample MinSampleValue MaxSampleValue SampleFormat SMinSampleValue SMaxSampleValue"
    " ExtraSamples StripOffsets StripByteCounts TileOffsets TileByteCounts FreeOffsets"
    " FreeByteCounts GrayResponseCurve TransferFunction TransferRange ColorMap JpegQTables"
    " JpegDCTables JpegACTables JPEGTables ReferenceBlackWhite OECF CFAPattern"
    " SpatialFrequencyResponse"
    " CompositeImageExposureTimes"
)
