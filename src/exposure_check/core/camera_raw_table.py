"""What the settings of Camera Raw and Lightroom give away, field by field.

They are written into XMP under `crs`. The names are those that the exiv2
library lists, and those that Adobe's newer versions write. Most say how a
photo was developed. Others name a file, a folder, a camera or a person's own
preset. A name that is not here is unknown, as in every other table.
"""

from typing import Final

from exposure_check.core.field_table import FieldTable, FileCategoryKey, table

_K = FileCategoryKey
_COLOURS: Final = ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
_FOR_EACH_COLOUR: Final = (
    "HueAdjustment",
    "SaturationAdjustment",
    "LuminanceAdjustment",
    "GrayMixer",
)

CAMERA_RAW: Final[FieldTable] = table(
    " ".join(f"{setting}{colour}" for setting in _FOR_EACH_COLOUR for colour in _COLOURS)
    # Light and colour.
    + " AutoBrightness AutoContrast AutoExposure AutoShadows AutoTone AutoWhiteVersion BlueHue"
    " BlueSaturation Brightness ChromaticAberrationB ChromaticAberrationR Clarity Clarity2012"
    " ColorGradeBlending ColorGradeGlobalHue ColorGradeGlobalLum ColorGradeGlobalSat"
    " ColorGradeHighlightLum ColorGradeMidtoneHue ColorGradeMidtoneLum ColorGradeMidtoneSat"
    " ColorGradeShadowLum Contrast Contrast2012 ConvertToGrayscale Dehaze Exposure Exposure2012"
    " FillLight GreenHue GreenSaturation HDREditMode HDRMaxValue HighlightRecovery"
    " Highlights2012 IncrementalTemperature IncrementalTint ParametricDarks"
    " ParametricHighlightSplit ParametricHighlights ParametricLights ParametricMidtoneSplit"
    " ParametricShadowSplit ParametricShadows RedHue RedSaturation Saturation ShadowTint Shadows"
    " Shadows2012 Blacks2012 Whites2012 SplitToningBalance SplitToningHighlightHue"
    " SplitToningHighlightSaturation SplitToningShadowHue SplitToningShadowSaturation"
    " Temperature Texture Tint ToneCurve ToneCurveBlue ToneCurveGreen ToneCurvePV2012"
    " ToneCurvePV2012Blue ToneCurvePV2012Green ToneCurvePV2012Red ToneCurveRed Vibrance"
    " WhiteBalance"
    # Sharpness, noise and effects.
    " ColorNoiseReduction ColorNoiseReductionDetail ColorNoiseReductionSmoothness Defringe"
    " DefringeGreenAmount DefringeGreenHueHi DefringeGreenHueLo DefringePurpleAmount"
    " DefringePurpleHueHi DefringePurpleHueLo GrainAmount GrainFrequency GrainSeed GrainSize"
    " LuminanceNoiseReductionContrast LuminanceNoiseReductionDetail LuminanceSmoothing"
    " MoireFilter PostCropVignetteAmount PostCropVignetteFeather"
    " PostCropVignetteHighlightContrast PostCropVignetteMidpoint PostCropVignetteRoundness"
    " PostCropVignetteStyle SharpenDetail SharpenEdgeMasking SharpenRadius Sharpness Smoothness"
    " VignetteAmount VignetteMidpoint"
    # The crop, the lens and the perspective.
    " AutoLateralCA CropAngle CropBottom CropConstrainToWarp CropHeight CropLeft CropRight"
    " CropTop CropUnit CropUnits CropWidth HasCrop LensManualDistortionAmount"
    " LensProfileChromaticAberrationScale LensProfileDistortionScale LensProfileEnable"
    " LensProfileMatchKeyIsRaw LensProfileMatchKeySensorFormatFactor LensProfileSetup"
    " LensProfileVignettingScale PerspectiveAspect PerspectiveHorizontal PerspectiveRotate"
    " PerspectiveScale PerspectiveUpright PerspectiveVertical PerspectiveX PerspectiveY"
    " UprightCenterMode UprightCenterNormX UprightCenterNormY UprightFocalLength35mm"
    " UprightFocalMode UprightPreview UprightTransformCount UprightTransform_0"
    " UprightTransform_1 UprightTransform_2 UprightTransform_3 UprightTransform_4"
    " UprightTransform_5 UprightVersion"
    # Local corrections, masks and retouching.
    " Alpha Angle Bottom CenterValue CenterWeight CircularGradientBasedCorrections"
    " CorrectionActive CorrectionAmount CorrectionMasks Dabs Feather Flipped Flow FullX FullY"
    " GradientBasedCorrections Left LocalBlacks2012 LocalBrightness LocalClarity"
    " LocalClarity2012 LocalContrast LocalContrast2012 LocalDefringe LocalDehaze LocalExposure"
    " LocalExposure2012 LocalHighlights2012 LocalHue LocalLuminanceNoise LocalMoire"
    " LocalSaturation LocalShadows2012 LocalSharpness LocalTemperature LocalTexture LocalTint"
    " LocalToningHue LocalToningSaturation LocalWhites2012 MaskActive MaskBlendMode"
    " MaskGroupBasedCorrections MaskInverted MaskValue Method Midpoint OffsetY Opacity"
    " PaintBasedCorrections PerimeterValue Radius RedEyeInfo RetouchAreas RetouchInfo Right"
    " Roundness Seed SizeX SizeY SourceState SourceX SpotType Top What X Y ZeroX ZeroY"
    # The settings and presets themselves. A look holds its settings in Parameters.
    " AlreadyApplied Amount DNGIgnoreSidecars DefaultAutoGray DefaultAutoTone"
    " DefaultsSpecificToISO DefaultsSpecificToSerial HasSettings JPEGHandling Look"
    " NegativeCacheLargePreviewSize NegativeCacheMaximumSize OverrideLookVignette Parameters"
    " ProcessVersion SupportsAmount SupportsColor SupportsHighDynamicRange SupportsMonochrome"
    " SupportsNormalDynamicRange SupportsOutputReferred SupportsSceneReferred TIFFHandling",
    {
        _K.PERSON: "Copyright",
        _K.CONTACT: "ContactInfo",
        # A lens profile and its checksum tell which lens, and often which camera.
        _K.DEVICE: "CameraModelRestriction CameraProfile CameraProfileDigest LensProfileDigest"
        " LensProfileMatchKeyCameraModelName LensProfileMatchKeyExifMake"
        " LensProfileMatchKeyExifModel LensProfileMatchKeyLensID LensProfileMatchKeyLensInfo"
        " LensProfileMatchKeyLensName LensProfileName",
        _K.SOFTWARE: "Converter Version",
        _K.IDENTIFIER: "CorrectionSyncID InputDigest MaskDigest MaskSyncID UUID"
        " UprightDependentDigest",
        _K.FILE_NAME: "Filename LensProfileFilename NegativeCachePath RawFileName",
        # People name their own presets, looks, curves and masks.
        _K.FREE_TEXT: "Cluster CorrectionName Description Group LookName MaskName Name PresetType"
        " ShortName SortName ToneCurveName ToneCurveName2012",
    },
    prefix="crs:",
)
