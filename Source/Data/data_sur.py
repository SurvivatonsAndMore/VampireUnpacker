import json
import sys
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable

from Source.Config.config import DLC
from Source.Data.meta_data import MetaDataHandler, to_current_game_path
from Source.Utility.constants import DATA_MANAGER_SETTINGS, BUNDLE_MANIFEST_DATA, COMPOUND_DATA, \
    DATA_FOLDER, PROGRESS_BAR_FUNC_TYPE, PROGRESS_BAR_FUNC_DEFAULT, GENERATED
from Source.Utility.popups import WarningPopup
from Source.Utility.special_classes import Objectless
from Source.Utility.timer import Timeit
from Source.Utility.unity_parser import UnityDoc
from Source.Utility.utility import to_pascalcase, clean_all_json, clean_commas_json, fix_unquoted_property_json


class DataType(StrEnum):
    ACHIEVEMENT = "Achievement"
    ADVENTURE = "Adventure"
    ADVENTURE_MERCHANTS = "AdventureMerchants"
    ADVENTURE_STAGE = "AdventureStage"
    ADVENTURE_STAGE_SET = "AdventureStageSet"
    ALBUM = "Album"
    ARCANA = "Arcana"
    CHARACTER = "Character"
    CPU = "Cpu"
    CUSTOM_MERCHANTS = "CustomMerchants"
    ENEMY = "Enemy"
    HIT_VFX = "HitVfx"
    ITEM = "Item"
    LIMIT_BREAK = "LimitBreak"
    MUSIC = "Music"
    POWER_UP = "PowerUp"
    PROPS = "Props"
    SECRET = "Secret"
    STAGE = "Stage"
    WEAPON = "Weapon"

    # WHRS
    SILOS = "Silos"
    PAINT = "Paint"

    NONE = "__None"

    @classmethod
    def get_all_types(cls) -> set["DataType"]:
        return {*cls}.difference({DataType.NONE})

    @staticmethod
    def from_data_file(data_file_key: str) -> "DataType":
        match data_file_key:
            case "_AchievementDataJsonAsset":
                return DataType.ACHIEVEMENT
            case "_ArcanaDataJsonAsset":
                return DataType.ARCANA
            case "_CharacterDataJsonAsset":
                return DataType.CHARACTER
            case "_EnemyDataJsonAsset":
                return DataType.ENEMY
            case "_HitVfxDataJsonAsset":
                return DataType.HIT_VFX
            case "_ItemDataJsonAsset":
                return DataType.ITEM
            case "_LimitBreakDataJsonAsset":
                return DataType.LIMIT_BREAK
            case "_MusicDataJsonAsset":
                return DataType.MUSIC
            case "_PowerUpDataJsonAsset":
                return DataType.POWER_UP
            case "_PropsDataJsonAsset":
                return DataType.PROPS
            case "_SecretsDataJsonAsset":
                return DataType.SECRET
            case "_StageDataJsonAsset":
                return DataType.STAGE
            case "_WeaponDataJsonAsset":
                return DataType.WEAPON
            case "_AlbumDataJsonAsset":
                return DataType.ALBUM
            case "_CustomMerchantsDataJsonAsset":
                return DataType.CUSTOM_MERCHANTS
            case "_AllCPUAsset":
                return DataType.CPU
            case "_AdventureDataJsonAsset":
                return DataType.ADVENTURE
            case "_AdventuresStageSetDataJsonAsset":
                return DataType.ADVENTURE_STAGE_SET
            case "_AdventuresStagesJsonAsset":
                return DataType.ADVENTURE_STAGE
            case "_AdventuresMerchantsDataJsonAsset":
                return DataType.ADVENTURE_MERCHANTS

            # WHRS
            case "_SilosDataJsonAsset":
                return DataType.SILOS
            case "_PaintPotsDataJsonAsset":
                return DataType.PAINT
            case "_LimitlessDataJsonAsset":
                return DataType.LIMIT_BREAK

        return DataType.NONE


class DataFile:
    data_type: DataType | COMPOUND_DATA

    init_func: Callable[[], tuple[str, dict[str, Any]]]  # return tuple[raw_text, data]

    __data: dict[str, Any] | None = None
    __raw_text: str | None = None

    def __repr__(self):
        return f"<{self.__class__.__name__}: {self.data_type}>"

    def __init__(self, *, data_type: DataType | COMPOUND_DATA, init_func: Callable[[], tuple[str, dict[str, Any]]]):
        self.data_type = data_type
        self.init_func = init_func

    @staticmethod
    def from_guid(
            data_type: DataType,
            guid: str
    ) -> DataFile:
        def __data_by_guid() -> tuple[str, dict[str, Any]]:
            path = MetaDataHandler.get_path_by_guid_no_meta(guid)
            assert path is not None

            raw_text = path.read_text(encoding="UTF-8-SIG", errors='ignore')

            data = json.loads(clean_all_json(raw_text))

            return raw_text, data

        return DataFile(data_type=data_type, init_func=__data_by_guid)

    @staticmethod
    def from_concat(
            data_to_concat: dict[DLC, DataFile]
    ) -> DataFile:
        def __data_by_concat() -> tuple[str, dict[str, Any]]:
            data = _concatenate(data_to_concat)
            raw_text = json.dumps(data, ensure_ascii=False, indent=2)

            return raw_text, data

        return DataFile(data_type=COMPOUND_DATA, init_func=__data_by_concat)

    def __load(self):
        if self.__data:
            return

        self.__raw_text, self.__data = self.init_func()

    def data(self) -> dict[str, Any]:
        self.__load()
        assert self.__data is not None
        return self.__data

    def raw_text(self) -> str:
        self.__load()
        assert self.__raw_text is not None
        return self.__raw_text

    def raw_text_cleaned_commas_fix_unquoted(self) -> str:
        return fix_unquoted_property_json(clean_commas_json(self.raw_text()))

    def raw_text_strict(self) -> str:
        return clean_all_json(self.raw_text())


def _concatenate(data_to_concat: dict[DLC, DataFile]):
    out_data: dict[str, Any] = {}
    index_start = 0
    for dlc_type in DLC.get_all_types():
        index_cur = 0

        data_file = data_to_concat.get(dlc_type)
        if not data_file:
            continue

        data = data_file.data()

        if data_file.data_type not in [DataType.ADVENTURE_STAGE_SET]:

            # add contentGroup aka dlc
            cg = dlc_type.value.code_name

            ## Monster condition ;-)
            has_cg = False
            for k, v in data.items():
                vv = v
                while isinstance(vv, list) and vv:
                    vv = vv[0]
                if isinstance(vv, dict) and vv.get("contentGroup"):
                    has_cg = True
                    break

            if not has_cg:
                for k, v in data.items():
                    vv = v
                    while isinstance(vv, list) and vv:
                        vv = vv[0]
                    if isinstance(vv, dict) and not vv.get("contentGroup"):
                        vv["contentGroup"] = cg

            same_id = []

            for j, (k, v) in enumerate(data.items()):
                if len(v) <= 0:
                    continue

                vv = v
                while isinstance(vv, list):
                    vv = vv[0]

                if not all([isinstance(v, (dict, list)) for k, v in vv.items()]):
                    index_cur = j + index_start
                    vv["_index"] = index_cur

                if out_data.get(k):
                    same_id.append(k)
                    vv["_note"] = f"Found object with same id: {k}. Saved this object with different id"

            for _id in same_id:
                new_id = f"{_id}_DOUBLE"
                data[new_id] = data[_id]
                del data[_id]

        out_data.update(data)

        index_start = index_cur + 1

    return out_data


class DataHandler(Objectless):
    _loaded_data: dict[DLC, dict[DataType, DataFile]] = {}
    _concat_data: dict[DataType, DataFile] = {}

    @classmethod
    def unload(cls) -> None:
        cls._loaded_data.clear()
        cls._concat_data.clear()

    @classmethod
    def load(cls):
        if cls._loaded_data:
            return

        ## VS: "DataManagerSettings", Other: "BundleManifestData - [code_name (id) in PascalCase]"
        loaded_data = {}

        data_manager_settings = list(
            MetaDataHandler.filter_paths(lambda name_path: DATA_MANAGER_SETTINGS.lower() in name_path[0]))

        if data_manager_settings:
            doc = UnityDoc.yaml_parse_file(data_manager_settings[0][1].with_suffix(""))
            loaded_data[MetaDataHandler.loaded_game.get_default_dlc()] = doc.entries[0].data['_Settings']

        all_dlc_types = DLC.get_all_types_by_game(MetaDataHandler.loaded_game)
        dlc_datas = MetaDataHandler.filter_paths(lambda name_path: BUNDLE_MANIFEST_DATA.lower() in name_path[0])
        for name, path in dlc_datas:
            for dlc_type in all_dlc_types:
                if to_pascalcase(dlc_type.value.code_name).lower() in name:
                    doc = UnityDoc.yaml_parse_file(path.with_suffix(""))
                    loaded_data[dlc_type] = doc.entries[0].data['_DataFiles']
                    break

        for dlc_type, data in loaded_data.items():
            current_dlc: dict[DataType, DataFile] = {}
            for key, file in data.items():
                if len(file) > 1:
                    data_type = DataType.from_data_file(key)

                    if data_type == DataType.NONE:
                        print(f"Skipping {data_type=} ({key}). "
                              "This message most likely means that new DataType was added", file=sys.stderr)
                        continue

                    current_dlc[data_type] = DataFile.from_guid(data_type, file["guid"])

            cls._loaded_data[dlc_type] = current_dlc

        for data_type in DataType.get_all_types():
            concat_data: dict[DLC, DataFile] = {
                dlc_type: _data
                for dlc_type in all_dlc_types
                if (_data := cls._loaded_data.get(dlc_type, {}).get(data_type)) is not None
            }
            cls._concat_data[data_type] = DataFile.from_concat(concat_data)

    @classmethod
    def get_dict_by_dlc_type(cls, dlc_type: DLC | COMPOUND_DATA) -> dict[DataType, DataFile] | None:
        cls.load()
        if dlc_type == COMPOUND_DATA:
            return cls._concat_data
        else:
            return cls._loaded_data.get(dlc_type)

    @classmethod
    def get_data(cls, dlc_type: DLC | COMPOUND_DATA, data_type: DataType) -> DataFile | None:
        return (cls.get_dict_by_dlc_type(dlc_type) or {}).get(data_type)

    @classmethod
    def get_total_amount(cls) -> int:
        cls.load()
        return sum(len(dfs) for dfs in cls._loaded_data.values())


def get_available_data_by_dlc(dlc: DLC | COMPOUND_DATA) -> dict[DataType, DataFile] | None:
    return DataHandler.get_dict_by_dlc_type(dlc)


def make_meta_file_folder_structure() -> Path:
    save_path = to_current_game_path(DATA_FOLDER)
    save_path.mkdir(parents=True, exist_ok=True)
    save_path /= "Metadata.json"

    folder_meta_data = {
        dlc_type.value.full_name: [dlc.value for dlc in DataHandler.get_dict_by_dlc_type(dlc_type).keys()]
        for dlc_type in DLC.get_all_types_by_game(MetaDataHandler.loaded_game)
        if DataHandler.get_dict_by_dlc_type(dlc_type) is not None
    }
    save_path.write_text(json.dumps(folder_meta_data, ensure_ascii=False, indent=2))

    return save_path


def dump_all_data(
        func_progress_bar_set_percent: PROGRESS_BAR_FUNC_TYPE = PROGRESS_BAR_FUNC_DEFAULT
) -> tuple[Path, WarningPopup | None]:
    _timeit = Timeit()

    data_path = to_current_game_path(DATA_FOLDER)
    total_amount = DataHandler.get_total_amount()
    i = 0

    errors = []
    dlc_types = DLC.get_all_types_by_game(MetaDataHandler.loaded_game)
    for dlc_type in dlc_types:
        save_path = data_path / dlc_type.value.full_name
        save_path.mkdir(parents=True, exist_ok=True)

        data_files = DataHandler.get_dict_by_dlc_type(dlc_type)

        if data_files is None:
            print(f"Skipped data for DLC: {dlc_type}. Data not available for this DLC.")
            continue

        for data_type, data_file in data_files.items():
            func_progress_bar_set_percent(i := i + 1, total_amount,
                                          f"{dlc_type.value.full_name} - {data_type.value} {_timeit!r}")
            try:
                with open((save_path / data_type.value).with_suffix(".json"), mode="w", encoding="UTF-8") as f:
                    f.write(data_file.raw_text_cleaned_commas_fix_unquoted())
            except json.decoder.JSONDecodeError as e:
                errors.append(f"{data_type.value}: {e.msg}")

    warning_popup = None
    if errors:
        warning_popup = WarningPopup(
            "Skipped generation",
            f"Skipped generation of {len(errors)} data files:\n{'\n'.join(errors)}",
        )

    return data_path, warning_popup


def dump_merged_data(
        func_progress_bar_set_percent: PROGRESS_BAR_FUNC_TYPE = PROGRESS_BAR_FUNC_DEFAULT
) -> tuple[Path, WarningPopup | None]:
    _timeit = Timeit()

    save_path = to_current_game_path(DATA_FOLDER) / GENERATED
    save_path.mkdir(parents=True, exist_ok=True)

    data_types = DataType.get_all_types()
    total_amount = len(data_types)
    i = 0

    errors = []
    for data_type in data_types:
        func_progress_bar_set_percent(i := i + 1, total_amount, f"{data_type.value} {_timeit!r}")

        data_file = DataHandler.get_data(COMPOUND_DATA, data_type)
        try:
            with open((save_path / data_type.value).with_suffix(".json"), mode="w", encoding="UTF-8") as f:
                f.write(data_file.raw_text())
        except json.decoder.JSONDecodeError as e:
            errors.append(f"{data_type.value}: {e.msg}")

    warning_popup = None
    if errors:
        warning_popup = WarningPopup(
            "Skipped generation",
            f"Skipped generation of {len(errors)} data files:\n{'\n'.join(errors)}",
        )

    return save_path, warning_popup


if __name__ == "__main__":
    DataHandler.load()


def __get_all_fields(dlc_type: DLC | COMPOUND_DATA, data_type: DataType):
    data = DataHandler.get_data(dlc_type, data_type).data()
    entry = None
    for k, v in data.items():
        entry = v
        break

    fields_data = [{}]

    for _id, vals in data.items():
        lst = vals
        if not isinstance(entry, list):
            lst = [vals]

        for i, d in enumerate(lst):
            if len(fields_data) < i + 1:
                fields_data.append({})
            for k, v in d.items():
                if k in fields_data[i]:
                    if type(v) != fields_data[i][k][0]:
                        continue

                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    if k not in fields_data[i]:
                        fields_data[i][k] = [type(v), 1e10, -1e10]  # type, min, max

                    fields_data[i][k][1] = min(fields_data[i][k][1], v)
                    fields_data[i][k][2] = max(fields_data[i][k][2], v)
                elif isinstance(v, (list, dict)):
                    if k not in fields_data[i]:
                        fields_data[i][k] = [type(v), []]  # type, min, max
                    fields_data[i][k][-1].append(v)
                else:
                    if k not in fields_data[i]:
                        fields_data[i][k] = [type(v), set()]  # type, min, max
                    fields_data[i][k][-1].add(v)

    return fields_data
