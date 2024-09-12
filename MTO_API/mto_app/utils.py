from enum import IntEnum, StrEnum


class OTIFTags(IntEnum):
    OTIFNone = 0,
    OT_False_IF_False = 1,
    OT_True_IF_True = 2,
    OT_True_IF_False = 3,
    OT_False_IF_True = 4,

class DBR_Settings(StrEnum):
    delivery_tolerance = 'DeliveryTolerance',
    mfg_tolerance = 'MfgTolerance',
    unit_of_measurement = 'UnitOfMeasurement',
    unresolved_reason_threshold = 'UnresolvedReasonThreshold',
    emergent_reason_threshold = 'EmergentReasonThreshold'

class Report_Configurations(StrEnum):
    OT_failed_difference_range = 'OTFailedDifferenceRange',
    IF_failed_difference_range_in_percent = 'IFfailedDifferenceRangeInPercent'
    