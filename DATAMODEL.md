# `climate` data model

Classes of the `climate` module and their published properties, generated from `DATAMODEL.json` by `.github/datamodel.py`; don't edit this file, run `python3 .github/datamodel.py` instead.

Members are `type name [unit]`; an `object` property shows the class it refers to as `object~class~` when it refers to one class. Solid arrows are published inheritance (gridlabd `PT_INHERIT`): the class has its parent's properties. Dotted arrows are `object` properties that refer to another class of the module shown in the same diagram, labeled with the names of those properties. A parent class shown without members is drawn in full in another diagram. `DATAMODEL.json` has the keywords, flags, defaults, and descriptions.

## Overview

All the classes, with inheritance and references, without their members.

```mermaid
classDiagram
    direction LR
    class climate
    class weather
    class csv_reader
    climate ..> csv_reader : reader
```

## Classes

The classes with their published properties.

```mermaid
classDiagram
    direction LR
    class climate {
        double solar_elevation [rad]
        double solar_azimuth [rad]
        double solar_zenith [rad]
        char256 city
        char1024 tmyfile
        double temperature [degF]
        double humidity [pu]
        double solar_flux [W/sf]
        double solar_direct [W/sf]
        double solar_diffuse [W/sf]
        double solar_global [W/sf]
        double extraterrestrial_global_horizontal [W/sf]
        double extraterrestrial_direct_normal [W/sf]
        double pressure [mbar]
        double wind_speed [m/s]
        double wind_dir [deg]
        double wind_gust [m/s]
        double record.low [degF]
        int32 record.low_day
        double record.high [degF]
        int32 record.high_day
        double record.solar [W/sf]
        double rainfall [in/h]
        double snowdepth [in]
        enumeration interpolate
        double solar_horiz
        double solar_north
        double solar_northeast
        double solar_east
        double solar_southeast
        double solar_south
        double solar_southwest
        double solar_west
        double solar_northwest
        double solar_raw [W/sf]
        double ground_reflectivity [pu]
        object~csv_reader~ reader
        char1024 forecast
        enumeration cloud_model
        double cloud_opacity [pu]
        double opq_sky_cov [pu]
        double cloud_speed_factor [pu]
        double solar_cloud_direct [W/sf]
        double solar_cloud_diffuse [W/sf]
        double solar_cloud_global [W/sf]
        double cloud_alpha [pu]
        double cloud_num_layers [pu]
        double cloud_aerosol_transmissivity [pu]
        double heat_index [degF]
    }
    class weather {
        double temperature [degF]
        double humidity [%]
        double solar_direct [W/sf]
        double solar_diffuse [W/sf]
        double solar_global [W/sf]
        double global_horizontal_extra [W/sf]
        double wind_speed [mph]
        double wind_dir [deg]
        double opq_sky_cov [pu]
        double tot_sky_cov [pu]
        double rainfall [in/h]
        double snowdepth [in]
        double pressure [mbar]
        int16 month
        int16 day
        int16 hour
        int16 minute
        int16 second
    }
    class csv_reader {
        int32 index
        char32 city_name
        char32 state_name
        double lat_deg
        double lat_min
        double long_deg
        double long_min
        double low_temp
        double high_temp
        double peak_solar
        int32 elevation
        enumeration status
        char32 timefmt
        char32 timezone
        double timezone_offset
        char256 columns
        char256 filename
    }
    climate ..> csv_reader : reader
```
