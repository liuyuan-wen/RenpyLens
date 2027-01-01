"""Register shipped plugins and maintain unmodified installations of the game tools."""
from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
import json
import hashlib
import os
import stat

from .feature_packages import BUILTIN_CHANNEL_ID, GAME_TOOL_PLUGIN_IDS, REQUIRED_PLUGINS
from renpylens_sdk import PluginError
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.versions import version_matches

TOOL_CACHE_DIRECTORIES = ('node_modules', '__pycache__', '.pytest_cache')
# Whole-package fingerprints of the two Windows 2.0.0 preview distributions
# and the 1.0.0 source and runtime trees shipped before installation receipts.
_LEGACY_TOOL_DIGESTS = {
    'renpylens-tools.renpy': {
        '00d8c998963d321787892b1a7943a82467bffff5aa198a37fcd72c07143a6928',
        '10a609a08b1db730721c23596f248a396a6f4a83feb90b78cfd7f1f345036979',
        'f745ee9b590e622881195f9303daf6add37c03870c422b9899ece0f19274ed7a',
    },
    'renpylens-tools.rpgmaker': {
        'de14ee7a52a0ddd1acd2abe001338c534d1f3c99af6d3c8ebb29d85686e55fb4',
        '16ce3d50d13dc702d5ba6b8d5f07c5d090d5dc3772e02a3c78a45f377aa99aba',
        '088aed8ac46747094406297e4406a0fc3887d06861846015c00e2c99166636c5',
    },
}

_AUTOMATIC_NAMES_PREVIOUS_BUILDS = (
    (Path('.'), (
        '6750fceb0dc0d2026e51a95982c4e59044303eb3f479b82b89fca2decb9bd1f2',
        '89979273acdebb54bd7ab7ce157fef346f38c9a5254332534e03b2fe4148f120',
    )),
)
_BUILTIN_CHANNEL_PREVIOUS_BUILDS = (
    (Path('.'), (
        'a06d7b92b692e99b46f27d19e89f74feb254cdc0dd08828b10d086cfd89546cc',
        'd3aa396b20cc176f54cc1ec846467a434c65056624421bba155a743a793fa113',
        '6f7a3362cfa9248d8a84301b00eb0ba6305a02edeecf9a4bde6b5c6b51518b36',
        'ec59c7b99c0f0ec1995211db8897954c88772471fc3d8d9b3480739005628729',
    )),
)


def ui_metadata(manifest):
    """Ignore the duplicate application shortcut in older game-tool manifests."""
    locales, ui = deepcopy(manifest.locales), deepcopy(manifest.ui)
    if manifest.id in GAME_TOOL_PLUGIN_IDS and 'settings' in ui:
        ui['settings'] = [row for row in ui['settings'] if not (
            row.get('id') == row.get('window') == 'settings' and row.get('page', 'application') == 'application'
            and not row.get('fields') and not row.get('panel'))]
    return locales, ui


# Reviewed component receipts bind the entire build-info (including binary SHA and
# any fields present) to the executable manifest, excluding independently editable help.
_OFFICIAL_RECEIPTS = {
    'renpylens-automatic.names': {
        '.': {
            '9d39d96f3f4a0fa727081d53ec452be4158b657f9e3145a1f35f2b25f6ec00b9',
            'ef3c8f5a4fbf57aec9b5ec709e884fd7005b5c07522c9239ff33c18cb90d538a',
            'ff0469dee87a128432dd48323e68ad05b52d46846f2dff85bac1644fc587a116',
            'b61d6a890e80963a5c36e548609acdf8bae9bf4ca47ac0c51c2d4dd7fc5db4a4',
            '4881d1506e572393c5c73710ab68cfcfe5de36b80dc5b6d8e2923e30226a5999',
            'ab5c876b958b9ad0147b5fd74f4f7c0aa3215459d20e90b3981c021980a78db2',
            'e05b52ebea17abdf5f533698868defa4325ae0ed757c9552e2c092bdffe70fdb',
        },
    },
    'renpylens-story.prefetch': {
        '.': {
            '1a892c9351e907369a41f9769e6b3875c7ce8195684fd705b2163c9c363dec83',
            'ecd075ee33162f42cfa6593fd25cafc87480c080ee86ff83411d9755ad01fee1',
            'a50f42460af39d02689cb5311bee2b6687582a5cd057b0d9e6c19523d33a185f',
            '7d38b3433d17a06fc9295c00dcb7b57544d4237961c5e16e2be5acf0a0212c84',
            '623e2ce0a5e3353aa9b82b2c04475d25b148366cea472e56f121900567944126',
            'fdddfa24283b15da7babeb654dd5c19541d36eaefa5c83b08a402e4aeb8c71bc',
            '0c1fde68afde223aad9f9d826abee3fd79304f06b2cedfd07197c9a03808e246',
        },
        'native/nwjs/windows-ia32-napi1': {
            '7298a559d976ba3203f7c2a4ae66f86830add822cbe707fcba0f543103fb26be',
            'e4c8f5f4491d25f7bba9842e84ba66a01e5f90687a175c49e37a1fad1abfb120',
            'e4c61c2eb67d742bb75aa658f417e85bf3d4d0f50db1a37d783b1c81b0eab888',
            'bc9793fd64ace5166fb37c086f9748dab6fe7a6ae8b43cf67bce7e69ae0b2ecb',
            '89795f448f9ff899f54471e93d0add25ef296d3d391da2fea1e284b9d6da3651',
        },
        'native/nwjs/windows-ia32-v8-modules43-profile3.32': {
            '7a0895f31bf0ebcb9c5a62d8fac675c7b0af664c96d75eab1d19834c479f4e84',
            'a8091370b6568b2316e6df084139b32f1040e1ee149934391b1aa938d3fc857f',
            '9106ea689b6bdcef9c98a613f3b5e2959e31f784e21c88908c00ee14bfb79762',
            '6cbeae01d0081b2d868f3109dea7ff63c8ff235fb1ecc7da388c045414eaf0db',
            '7aaa1760d7d6978d0dcf1aed888aa1fed5ea376d030cfa856b9bec0c8118b319',
        },
        'native/nwjs/windows-x64-napi1': {
            'cb6f752a7d6bcbfd57a6ba71187500578bf19d56ac8a4a2fb57121428b080e65',
            'ae0abaf52cd8818412266b2984040221b7a776677d438b7de0a43dc5d21c25b7',
            '3d7d28f07af611627cd70c188bc493656a5abd30d723a4d1447d6145c2d5bc18',
            '1d19a6fc8b5e5b18cf4ea2a23bd2953a28ece740f1e0a3d30b8e72769921b890',
            'b039f46c94b581428b7e2691891797438e572c499b998bebbbd996ee4b32b20f',
        },
        'native/renpy/windows-x64-cp27': {
            'e45e14097642e6bd5ebb449f948910e8885d90e72db6d7b6bc8ef1dcc3ad8a0f',
            '8a4535619c1e2ab5781c6a4751c11e77484d6a660031bba7f0591885bd6c71e4',
            '4d71e2408a5d0e578f4f1caa408093006354f3c7e01b1ae791036c3e3b7c9405',
            'c9f8cb8d42a2dd6731609854a53c6265f4844f0845789a3aa545a40f690ad0f1',
            '7e1cfedcc55d1cff2648ae5fda7b651fe89c86b1ff44f1d04da90381bd5da762',
            'adbe986de7b8f617139f5fc0476a39363fae026aa0815a5f70667802c652faab',
            'cce270f33807c1a896814e83e54e411a84c0e4ab98def1e4d3816d2e3521d4b4',
        },
        'native/renpy/windows-x64-cp312': {
            'c9f665b564c990c226c6657c442726396fd8272ca0df2f0cec9818e1600f5bcb',
            '215016ffe592443ff82f55051e70b22d4c0c58100490871466789a5be9d5a136',
            'f32352c6a3f32798681b7fa7a48d6517373121f0dc9e82338f1eaf95919da1ed',
            '334d3a85d1dfd2433a5c6eb9cdc81985af038daa37eafff2ecc3f707c1b56f16',
            '241b6fc1b1583f38b7b1a0a6d0f4b8d2a65bec725f1a280a516f3d3f0a7c30fc',
            'b6450e5d5e3753d9eed230f323da0aef8d06ff68585dd2c1cbaea0dacf1de898',
            '8a24d2119039e32794b3769b450e5358056e1499aa9e891d681fa9804500457e',
        },
        'native/renpy/windows-x64-cp39': {
            '7352dd29be6816cf90e7c23bfc5d03e098b1e40aa096d2626ad12b1ea5623584',
            'b7f2b99d91e9bc92f6851047aaba4339cda7869de59e03538a56691d45572c8e',
            '3067cc79bb3a836986f6471aa45004297920d0588fb0c5ebb2e21a2383586270',
            '684e1a50c9e0448f3bd716016a572872d03fc4bda694b39489298dbee632066e',
            '9f9f1012706a20069181f233ab431d7324e93501365538d7ca368d1047576c28',
            '0e17f8dbabdb862b0e038e9156af2d8c44531c7bd53fb8191103dcf182d9d430',
            'a9658835a00ee0656e055ab1ed38f5464beed7ed79b2332963674610d47a7f20',
        },
        'native/renpy/windows-x86-cp27': {
            '5b53fb0051a0b1bbea1cc6c7f163e670eda1842393ea7993fddbeb501ee02d08',
            'd8be6317ec4ce0bd438f6166a4856f3e31fc3d356b2841e04cb7dbb60227e16a',
            '8db2818932ff88065e258c9eab3a5ee7ee721395bd21fb5a2a6d89d3653cddc1',
            '8cf39659bbca778ae3a03d111a6dd510999d45e2d5a0e670fce11d2d4da5586b',
            '4ef41de19754ce76df3009ba83ead28d6a26fba9af52ac56a2e31027c97112a8',
            '64b65a422fd69fe72f6be924fef4ac062e8a87cc30c2ff89984a76b613c881a1',
            'f2e545b75d202c5e4857c35bae87ae849c36fa39156b40a85e91ae186e217292',
        },
        'native/renpy/windows-x86-cp27-python27': {
            '0f57503a9574c0a6349e629562911c280b90c8f7fd4a6dc8fa78e2d153590f23',
            '88008e1b9a9a7b400fdd58891d6038ec861bae1ae3105dd2ac6187e7da6a71b8',
            'a4726965e46aaa1a496197fdaedb0b6ba87826f0634621a1307d741511938e74',
            '9f08c39d701b1f176fa958d3e82bf4f3f895b07a6c0f7f828151b9a5c6854485',
            '7c51c2e332aeada4cadd5b770945f07c5039a78d8c20b0acb83da193d5c5a6bf',
            'c7e829991724aa52e94eb8e6851a9fee1df0f969e7acdff2e20452e7de5c618e',
            'ee7086d3456d4a4a27eb0fdacc40c90ecee46bccf610d9f2e1b7b8fa0a9d99d9',
        },
    },
    'renpylens-embedded.mode': {
        '.': {
            '80841f32eb61cc7aa37586a85adee73b13f890a2fb9b7d95b739fb67c17a6cde',
            'f1105fe1e9dbfb0ff54c5cacd08594f3c400ce04339bd8e85630b72b8b1b6dcd',
            '2c6fdfc1700e3b98ce8a16326f10b12c4aa192ce910fcfe77fe5a8b738e59ad9',
            '97e8e5f7c60cb74136567d14c1cb086004fa7dcc9bb73745876fb0997f2356b7',
            '0ab7722739d8943bc61b29651e1449aab1c0ba2697817452c37bac7a30ab2fb2',
            'ed0ce2aee527588751a1ffb9830cba1a72f1d96e4a45bb23a2bb18a4ffe3e1ac',
            'b6972c422891a980da1cbc30548fde9938ae80ac655fd5c0077f6e2421755cce',
            'c6861463bd431561bfa10622e1f67d40e9f78119a7e8b3c35cd0686fc573ab23',
            '5f6a32ab8dc898cb1c9b59fbbdfd53a5858a9a02db31f091bd895032f787351f',
            '12285ea30fb80ebd566d2948f84dd146abb9de9121cf5d04a20ab8922e8a37b7',
            '90da90c135f6ccf278cc472285a98fe1318b308460751c1413a600575592dc4b',
            'c0b08111e230221d391020dce8503aa039ba7bc0d845dbb24ec30ec2c28e17eb',
            'b1965b54c209c7415876620821b1b675d325e296ad6e0d3373027017fb009aa3',
            '25566912dda62fbb062743bb0e364b8670e1ef9c0a0f58ec430203b520ca26bd',
        },
        'native/nwjs/windows-ia32-napi1': {
            'a4e7433fa925e9c2dd59f72a9261d1a7876d86706e86945048a44144dd74bad5',
            '68b80c2cbc8093d0be9265fc11a966f5e5aef5497d5f8205875422d558ed616d',
            '44a5045afd576bfa228036bb59e7adca205b8fdd35b9b066efc42d997b3720f9',
            '54b127001f63942dea02efdbe83757bffa07f248429a8e8eb8de63caa5254a52',
            '856383f371c9295927db3b403c3c17622c1c4bff247e08d8d29dad7bbc62610d',
            'd9352a69c9cc0330752126c85ce62ce097a125136f07e1fc853fc9e9d523270d',
        },
        'native/nwjs/windows-ia32-v8-modules43-profile3.32': {
            '0bb6a6553a90f728aa1e0c67366f8384362a2d129704886bb35843b2fc3a63a3',
            '4711115a3971490fc9d0161f44c662847b7aed5551a6ad6a844f65d21baaa823',
            '6365a780189f6b03d7b49593167b1c957fd3ada04fb5818f03c2164c063209a2',
            '61490f91360abbc4d54c2af12f846f16edd29e2fb1a3fedea2e8391270c4ef8b',
            'f802ef5ced4b15a6e06619622b742a1750376417ad1366dc66696ce8316963e5',
            '8db7ff3ba3a0667f4b571d9fcbb72d7e38d9d6156c5bcbd1da6ba13d9d6353f9',
        },
        'native/nwjs/windows-x64-napi1': {
            'ae7fd8c5b1385c212528471115e808fd9c7141533119e51a4aa42c9367c8c193',
            '2af5b85e271ed895e51c290b34d33c63bf4315829c44e0809757b606151ab427',
            '23fd940bf1ad35f22714d7d08fdb07b63b7a64bae55e7a66d4485e51f81ad6e8',
            '540caaa99f13d0715dee6d16c06a5b302b717f0ece58a25edd0e01e290a17542',
            '9686d2f9c50f44b9ea0a1adfffc4f3050c8e8ae61aafddb9b6f6c82f4ae05713',
            '3f1393a3b00791d39091f6942f056d96785a8e5a44341efb54b82ad856df0144',
        },
        'native/renpy/windows-x64-cp27': {
            '3ff5d27c2370b870f1e77f31bb4324056b1bee32896d8c7edd79990e9a1a19fd',
            '91aca8396356c3618c5d12cec636a17214920f770f169fdeb3f0efb3b6ceba57',
            '6abde81dd3e64002fe769de9a6e0b498d8957a4bbfefb8760cded90c3fdf7e4b',
            '7796270412cdefe0b529ca4e26c69500153d51c50ea1715e617cd6503a7076ab',
            'dfb9480c1e5afea660c4019bb614aebf941097709aeef96194a2c7f56380e3a2',
            '2f43548ba823ea3bc92aecde26e074b824cad0d8d92bdc5996d26ff26f91ab45',
            'c745662055dd01ae796a392abd93fcad6860110a892d328408b85883577a358f',
            'd8ef43111bca03a43bec112cfd918d01e5dfc9188bad2cdff8e3b5d5b523d93d',
            '345ea0f0358f3d83b5da6b2cbd9e6dc890edef55025b68987c7cfd318bbed82a',
            '305f0128833fa9bd48b0cd8b7bb75d8035cdcc3079cafebfcfed320ad307adfb',
            'b81ce45b9914811157ea337acde81cefde43cffb6b64752f0ecf1e32d643c657',
            '8a4636439f35df4e8c5024a6d1f0b345e1b7153bfefff84658a6019efba679f1',
            '92dc1447078501514139ad5b543881047207093802a0e1144a45116ee1c5ebf4',
        },
        'native/renpy/windows-x64-cp312': {
            'a89baa8ef98e550cebd8cdbe127439b2925427d86f3decb8159dd818a2c32aeb',
            'ef07903dc024e086ada92deee7a63d17777f6f59a283ac6847b2e039f2d7e566',
            'e3d45f65b807c93057e7699511190d68c5a3cc15621132fc3d0c5acac97436a6',
            '43008b69bc31450d721129e412f8f1c01c42eed2fbef1b7a565a20b8228bd60f',
            '02016ca697fd741cd4b0c6a60ddc964047f49db0c8c9bd617ee85b77c149ec08',
            '91cb58415603301c5ffe3fe84c3c46e9f08afc71d92835f7e898d019004c4f6c',
            '5802f07e7cbd0edf9f60f542fefcf7db3684c7a11a327c38d94b7d37c4a6dac3',
            '596aee3b534b60096acb56960f350a3d50f28f55d9e55de5d337899572591f4d',
            '8b7e8da9110a683f68629e06b2a48902290ec5fdd082906f0edf091c48f97534',
            'cf09ddb419c5bbf111e619762de9e234124d64a246e608ac6db7f74c120ed758',
            'edf51fd6f6ac8800a00cfc95e78db9428f6a4e9f3d53e5be5b4fd1b32cb48ddb',
            '51cec3104b3f0b3ff22e6cc86253cf90e9f131112d347bbcee02b6ab4caec96c',
            '10a185b53fa0e9d847a85bc9a87d923502d545b4367a71347b800951268d3e31',
            '1f185a00513e0aaf8989d228f3d580ec92f5aedaf8b1c1d747e66558495aefe1',
            '83ecdfa1aac2687f44fb863d7fd73ba27a8f531d21b4c09a68cd786c92987cdf',
        },
        'native/renpy/windows-x64-cp39': {
            'aac008c4100c707f2fa82b2aa00b58ab88adac89d9faba41ec1a4a5eb6140385',
            '819277148d7aa5e400c200557c93170eb3762b23c1b5da7233cb0dc781808e62',
            'fc417dd741a471db02b03dfbc74f70c0948e75a20dee6b089d8b5bbfc5dc6bd7',
            '74025acd7400c6fb42a5dec876ebe34e821505c066cd427ef1d3c496c03260f4',
            '33820d1166334ab8a7c370a7498b4b0848c83eb82292ee10c8a992de09c43a1a',
            '8f55dc57851558484ab11c512439607c9bc5894a421ffcb85da45dcb6ceb880a',
            '6d704904430bbf9b72e1ea55f2ef54abb3f232da68e80aa63a01f00e8ca78487',
            'a21db8c91b2eb9eed21c98bf57f467da26d2edc9b2d542e3db4cf94eb5d77ba0',
            'e07c787164301097ba21f9bfd896a125a1a45754ddd796bc1f7fc2133af128ee',
            'b27bdf6340999bbc0947100eea8f98a2c2de5800c740c41baddb7eb1e439eb2f',
            '3918918845d9c35bc5d6a9999b78eddd40a1cb3aea031904747c3880fceef7d7',
            'a43e8bb594fa3d401f21a02d5225db61d70594446d1e7c09ea1f8e2ec7745b28',
            'ccebb7e8ffadcc95e3023392a6fb8ede4a8c6cfd7a7c0d58ec226e36bc386982',
            '56a6c69eb19647db4ae10ed7d60fc2b227d327e7e9d9209bd509a649dab3316f',
            '636793968da9d730dfff10997d10271f42de7a44e72887ea3bd246209fdd1187',
            '829a4a92198d346a72e7a13c5cfa1c00ffc82a384024244b51fc626eda53d77c',
        },
        'native/renpy/windows-x86-cp27': {
            '51ba6556ef11750b2608b531bef4f768f53f3fc37f2725c3b4a9d40ab073bb9d',
            'ce17acc8507329ce95b5db76030df1bb388947ed1a4f65231647e11e21dd5d3f',
            '3329b1b9d8c62e6b8f5c0f221a03ecabe32f559b2345d01240d0ebec3124ea2c',
            '543848de0470c60115ab4a7d0f4f7c37ba87bd373dc8c2f4b4ba9ba69d977fbc',
            'f9d5e8cf0ec419e4813fd89509ccfe3d6a81c2f817d45d0ab8d1c15794b3be52',
            '1e46ca17a42da86fad664b4234e9380dec39fca64ac773dc6372cb49389bfea9',
            '7240d02119a756baa3149a2750126b640c0cd06dbbda2e55a5d13d8dc3d5094a',
            'd8a1caaa6dc9c6090033dc3852412d4d7a3d7fea314b8bb13caaee67d346bbe2',
            '610803ec9a18453e0f62a442710261fd8a502f24a826fede7c2a7c884604be6e',
            'd4b21378919bf78f1a35e5524d8bda031487540d6cda5a92437cf6cea638ab38',
            '22aaff7505bf90debb6b86cd3532d9898f4982c1765114ad692a0d0bb94b8262',
            '047afbca2263b825d73f80deda586ae96cb0539cccdef90730484b6218dd093e',
            'cf7e89269d99ebbeda06558eeddf92ec6569b1c0a821737133cadce9b35582d4',
        },
        'native/renpy/windows-x86-cp27-python27': {
            'cb0b5fff7cde9fff8a636f0d208a24bc562066fbb155d0e47c5edabcb1ab32bc',
            '69a02e975f501b49bff856c40aacff8523ee79384a0bc88f735505fc2989e48d',
            'e05953859089c834bfefeb05ab76782c757dcf189ad9144dbeadd5b6294f5568',
            'f3d2d90b4867902a61ea87c3050b5937dde6452b844857a7b5e7d7216d4c6de1',
            'faf0337c880d752d2e7227f19977b297db070b7a12e29ccffcae8349f8e25dd9',
            '8a9ece4bbc8d0fd97889ac78e51aa7aab98c07533f0d0cf2984318d4a83adecd',
            '3ac15d59ae65f2c1a50394a52b76415fc3bd03dcdff1c9cd3fddb215260b59e2',
            '77c87e1ec633481ff212f70a9fab722ccd8e0204fb8722069360306a77bfcdd1',
            'e87fa8e4e9cd729e0395a1e1659bff7e5a6af183d5d3d36fb96f028dc1ae237e',
            'fb438abbf0984170976a83fbed3111f2bb4f0383e8d6baee98b17b35db42ca77',
            '6957a8cab9f4b8dcc8c16a51aff01ae22cab28e57e0057b2f81e9b64fd5347e3',
            'd704b002e4b0b5895f3e07133bf6fb9aa4c3cb55d7c4e57321126002b8baa48e',
        },
    },
    'renpylens-font.adaptation': {
        '.': {'67ca6a4823ffdc2c6966a18d4a087938be053564d26ca92d4c287a0f177aa812',
              '513249c72ea7cc8c5b7a3369fa4779c389277b77146dc2874f19ce274ccbd82e',
            '69638d4f083497276193afee78366f0ece8e1d53528109e80200ca6f9dc9bebe',
              '380557e340c898b7a6c5ac6c51e69e98c6bf7e94ed8c32d02ec4b63694c25a65'},
    },
    'renpylens-channel.builtin': {
        '.': {
            '532f197e1efdb5d80f2eba0ce3ca69a0f34a6f17ad119620e478fcade5ba072e',
            'aafe8be0aa040c0a42d1c29b9550963b13dc47f82c41fa2b2e1b3ac9490a7401',
            '43804f46727ba98d664349814662a24a8e0df5aeccc726212ab3c0e08c506e75',
            '1cc99bec350db3a5d41d769f28938edae3d95a8c08cee0bee6702203969099f8',
            '6a01182c4c99f155fb4047e7963ee9cb87f7f877238bab6cf578876c525efdaa',
            'ed9dde673a9b7a0bbbeebf75a2731c29d602f5f0d1b64e2d31c9781a2caa8ebf',
        },
    },
}


MONITORED_PACKAGES = frozenset(_OFFICIAL_RECEIPTS)


def _contract(manifest):
    return {k:v for k,v in manifest.items() if k not in ('usage', 'locales')}


def _receipt_id(info, manifest):
    content = json.dumps([info, _contract(manifest)], sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(content.encode()).hexdigest()


def _linked(path):
    try:
        status = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _installed_stamp(root):
    """Detect edits made while staging, including unowned files we must retain."""
    result = {}
    for directory, folders, files in os.walk(root):
        for name in (*folders, *files):
            path = Path(directory, name)
            if _linked(path):
                raise ValueError('linked installed resource')
            status = path.stat()
            result[path.relative_to(root)] = (status.st_ino, status.st_size, status.st_mtime_ns)
    return result


def _object(path):
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError('invalid metadata: ' + path.name)
    return value


def _file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _receipt(directory, digests=None):
    info = _object(directory / 'build-info.json')
    name = info['binary']
    if not name or Path(name).name != name or ':' in name:
        raise ValueError('invalid binary filename')
    binary = directory / name
    digest = _file_hash(binary)
    if digest != info['binary_sha256']:
        raise ValueError('binary hash mismatch: ' + name)
    if digests is not None:
        digests[binary] = digest
    return info


def _verified_distribution(source, owner):
    package = _object(source / 'plugin.json')
    if package.get('id') != owner:
        raise ValueError('distribution owner mismatch')
    components = [Path('.')]
    for guest in package.get('native_guests', ()):
        root = Path(guest['root'])
        if root.parts[:1] != ('native',) or '..' in root.parts:
            raise ValueError('invalid guest root')
        families = sorted(p.relative_to(source) for p in (source / root).iterdir() if p.is_dir())
        if not families:
            raise ValueError('distribution has no guest family')
        components.extend(families)

    return {relative: (_receipt(source / relative),
                       _object(source / relative / 'plugin.json')) for relative in components}


def _bundle_changes(distribution, target, owner, digests):
    """Validate every installed component before proposing any replacements."""
    files = {}
    fresh = not target.exists()
    for relative, (new, manifest) in distribution.items():
        installed = target / relative
        if any(_linked(path) for path in (installed, *installed.parents) if path.is_relative_to(target)):
            raise ValueError('linked component: ' + relative.as_posix())
        if fresh or (relative != Path('.') and not installed.exists()):
            for name in (new['binary'], 'plugin.json', 'build-info.json'):
                files[relative / name] = None
            continue
        old = _receipt(installed, digests)
        if old['binary'] != new['binary']:
            raise ValueError('unrecognized binary name: ' + relative.as_posix())
        original = _object(installed / 'plugin.json')
        known = _receipt_id(old, original) in _OFFICIAL_RECEIPTS[owner].get(relative.as_posix(), ())
        if old != new:
            if not known:
                raise ValueError('unrecognized build receipt: ' + relative.as_posix())
            if old['binary_sha256'] != new['binary_sha256']:
                files[relative / new['binary']] = None
            files[relative / 'build-info.json'] = None

        if known:
            merged = {**_contract(manifest), **{k: original[k] for k in ('usage', 'locales') if k in original}}
        else:
            merged = original.copy()
            # An older installation with the current host binary may predate Guest deployment.
            if relative == Path('.') and 'native_guests' in manifest:
                merged.setdefault('native_guests', manifest['native_guests'])
            if _contract(merged) != _contract(manifest):
                raise ValueError('unrecognized manifest: ' + relative.as_posix())
        if merged != original:
            files[relative / 'plugin.json'] = (None if merged == manifest else
                (json.dumps(merged, ensure_ascii=False, indent=2) + '\n').encode())
    return files


def _recover_bundle(transaction, target):
    if not transaction.exists():
        return
    marker = transaction / ('owned-' + target.name)
    previous, staged = transaction / 'previous', transaction / 'staged'
    entries = set(transaction.iterdir())
    if not entries:
        transaction.rmdir()  # Interrupted before the marker or after cleanup.
        return
    if (entries - {previous, staged, marker} or not marker.is_file()
            or any(_linked(path) for path in entries)):
        raise ValueError('unrecognized upgrade directory')
    if previous.exists() and not target.exists():
        previous.rename(target)
    elif previous.exists() and staged.exists():
        raise ValueError('upgrade destination changed during recovery')
    for directory in (staged, previous):
        if directory.exists():
            shutil.rmtree(directory)
    marker.unlink()
    transaction.rmdir()


def sync_official_bundle(source, target, owner, *, verified=None):
    """Check a trusted distribution against a profile before any worker starts."""
    from profile_migration import _profile_write_lock
    source, target = Path(source), Path(target)
    transaction = target.with_name('.bundled-upgrade-' + target.name)
    try:
        if _linked(target) or _linked(target.parent) or _linked(transaction):
            raise ValueError('linked package directory')
        distribution = _verified_distribution(source, owner)
        # Common path is read-only, including the lock and transaction directory.
        if not transaction.exists():
            installed = {}
            if not _bundle_changes(distribution, target, owner, installed):
                if verified is not None:
                    verified.update(installed)
                return 'current'
        lock_id = hashlib.sha256(os.path.normcase(str(target.resolve())).encode()).hexdigest()
        with _profile_write_lock(Path(tempfile.gettempdir()) / ('renpylens-bundle-' + lock_id)):
            _recover_bundle(transaction, target)
            installed = {}
            changes = _bundle_changes(distribution, target, owner, installed)
            if not changes:
                if verified is not None:
                    verified.update(installed)
                return 'current'
            fresh = not target.exists()
            stamp = None if fresh else _installed_stamp(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            transaction.mkdir()
            (transaction / ('owned-' + target.name)).touch(exist_ok=False)
            stage = transaction / 'staged'
            try:
                if fresh:
                    stage.mkdir()
                    if (source / 'LICENSE').is_file():
                        changes[Path('LICENSE')] = None
                else:
                    shutil.copytree(target, stage, symlinks=True)
                for relative, content in changes.items():
                    destination = stage / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if content is None:
                        shutil.copy2(source / relative, destination)
                    else:
                        destination.write_bytes(content)
                staged = {}
                if _bundle_changes(distribution, stage, owner, staged):
                    raise ValueError('staged bundle changed during upgrade')
                if not fresh:
                    if _installed_stamp(target) != stamp:
                        raise ValueError('installed files changed during upgrade')
                    target.rename(transaction / 'previous')
                stage.rename(target)
                if verified is not None:
                    verified.update((target / path.relative_to(stage), digest) for path, digest in staged.items())
            finally:
                _recover_bundle(transaction, target)
            return 'installed' if fresh else 'updated'
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        # Only names/reason codes leave the installer, never absolute user paths.
        if isinstance(error, OSError):
            reason = type(error).__name__
            if error.filename:
                path = Path(error.filename)
                for base in (target, source):
                    if path.is_relative_to(base):
                        reason += ': ' + path.relative_to(base).as_posix()
                        break
        elif isinstance(error, RuntimeError):
            reason = 'another profile upgrade is in progress'
        elif type(error) is ValueError:
            reason = str(error)
        else:
            reason = 'invalid build metadata'
        return 'skipped: ' + reason


def _bundled_upgrade_files(source, target, builds):
    files=[]
    for relative,previous in builds:
        old_info=target/relative/'build-info.json'
        new_info=source/relative/'build-info.json'
        if not old_info.is_file() or not new_info.is_file():return False
        try:
            old=json.loads(old_info.read_bytes())
        except (ValueError, UnicodeError):
            return False
        new=json.loads(new_info.read_bytes())
        filename=new.get('binary','')
        if not filename or Path(filename).name!=filename or old.get('binary')!=filename:return False
        old_binary=target/relative/filename
        new_binary=source/relative/filename
        if not old_binary.is_file() or not new_binary.is_file():return False
        current=hashlib.sha256(old_binary.read_bytes()).hexdigest()
        replacement=hashlib.sha256(new_binary.read_bytes()).hexdigest()
        known = previous if isinstance(previous,tuple) else (previous,)
        if (current!=old.get('binary_sha256') or current not in (*known,replacement)
                or replacement!=new.get('binary_sha256')):
            return False
        if current!=replacement:
            files.extend((relative/filename,relative/'build-info.json'))
    return files


def _same_bundled_manifest(source, target):
    packaged = json.loads((source/'plugin.json').read_text(encoding='utf-8'))
    installed = json.loads((target/'plugin.json').read_text(encoding='utf-8'))
    return {k:v for k,v in packaged.items() if k not in ('usage','locales')} == {
        k:v for k,v in installed.items() if k not in ('usage','locales')}


def _replace_bundled_files(source, target, files):
    if not files:
        return False
    # The registry has not started workers yet. Publish the complete plugin
    # directory, retaining installed metadata, settings and other guest ABIs.
    with tempfile.TemporaryDirectory(prefix='.bundled-plugin-',dir=target.parent) as root:
        staged,old=Path(root)/'staged',Path(root)/'previous'
        shutil.copytree(target,staged,symlinks=True)
        for relative in files:
            destination=staged/relative
            if destination.is_symlink() or any(parent.is_symlink() for parent in destination.parents if parent!=staged):
                return False
            shutil.copy2(source/relative,destination)
        target.rename(old)
        try:
            staged.rename(target)
        except BaseException:
            old.rename(target)
            raise
    return True


def upgrade_legacy_preinstalled(source, target, plugin_id):
    """Preserve settings and custom code when migrating a known official build."""
    if plugin_id in ('renpylens-automatic.names', BUILTIN_CHANNEL_ID) and _same_bundled_manifest(source, target):
        previous = _BUILTIN_CHANNEL_PREVIOUS_BUILDS if plugin_id == BUILTIN_CHANNEL_ID else _AUTOMATIC_NAMES_PREVIOUS_BUILDS
        files = _bundled_upgrade_files(source, target, previous)
        if files:
            return _replace_bundled_files(source, target, files)
    if plugin_id in _OFFICIAL_RECEIPTS:
        return sync_official_bundle(source, target, plugin_id)


def tool_file_hashes(root):
    """Fingerprint the full package, including editable source and extra files."""
    def mode(path):
        status = path.lstat()
        if stat.S_ISLNK(status.st_mode) or (
                getattr(status, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f'Linked plugin resource: {path}')
        return status.st_mode

    def entries(directory):
        for path in directory.iterdir():
            if path.name in TOOL_CACHE_DIRECTORIES and path.is_dir():
                continue
            file_mode = mode(path)
            if stat.S_ISDIR(file_mode):
                yield from entries(path)
            elif stat.S_ISREG(file_mode):
                yield path
            else:
                raise ValueError(f'Unsupported plugin resource: {path}')

    try:
        if not stat.S_ISDIR(mode(root)):
            return None
        files = {}
        for path in sorted(entries(root)):
            with path.open('rb') as handle:
                files[path.relative_to(root).as_posix()] = hashlib.file_digest(handle, 'sha256').hexdigest()
        return files
    except (OSError, ValueError):
        return None


def tool_previously_installed(saved):
    # Old versions retained a config row when a preinstalled tool was removed.
    return saved is not None and saved.get('installation', 'removed') in ('installed', 'removed')


def _known_tool_files(owner, files, saved):
    if files is None:
        return False
    signature = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return files == saved.get('official_files') or signature in _LEGACY_TOOL_DIGESTS[owner]


def _seed_game_tool(registry, bundle, owner, existing, saved):
    from plugin_manager import read_manifest
    from .diagnostics import diagnostics
    values = {'enabled':False, **(saved or {})}
    if not existing and tool_previously_installed(saved):
        values['installation'] = 'removed'
        values.pop('official_files', None)
        return values
    if existing:
        values['installation'] = 'installed'
    if len(existing) > 1 or existing and existing[0].error:
        return values

    shipped = read_manifest(bundle)
    official_files = tool_file_hashes(bundle)
    if not official_files or shipped.error:
        return values if existing else saved
    current = existing[0] if existing else None
    current_files = tool_file_hashes(current.path) if current else None
    if current_files == official_files or current_files == {
        name:digest for name, digest in official_files.items() if not name.startswith('frontend/')
    }:
        values['official_files'] = current_files
        return values
    if current:
        try:
            newer = version_matches(current.version, '<' + shipped.version)
        except ValueError:
            # The manifest allows version labels that do not define an ordering.
            return values
        # App releases can ship revised resources without changing the tool's
        # own version. The complete prior receipt still proves an untouched copy.
        if not newer and current.version != shipped.version:
            return values
    if current and not _known_tool_files(owner, current_files, values):
        registry.bundled_updates[owner] = shipped.version
        return values
    try:
        registry.install_bundled_tool(bundle, owner, official_files=official_files, expected_files=current_files)
    except (OSError, PluginError, ServiceError) as error:
        diagnostics.exception('plugins', 'plugin.bundled_install_failed', error)
        if current:
            registry.bundled_updates[owner] = shipped.version
        return values if current else saved
    values.update(installation='installed', official_files=official_files)
    return values


def _prepare_official_packages(registry, settings):
    from .feature_packages import NATIVE_PLUGIN_IDS
    from .source_packages import official_root, native_distribution_directory, native_package_directory, native_package_label
    from .source_packages import development_native_package
    from .diagnostics import diagnostics
    from importlib.machinery import EXTENSION_SUFFIXES
    from profile_migration import _installed_preinstalled_paths
    import sys

    installed = _installed_preinstalled_paths(registry.root)
    official = official_root()
    frozen = getattr(sys, 'frozen', False)
    owners = NATIVE_PLUGIN_IDS if frozen else _OFFICIAL_RECEIPTS.keys() | {
        owner for owner in NATIVE_PLUGIN_IDS if development_native_package(owner) is not None}
    for owner in sorted(owners):
        verified = {}
        source = native_distribution_directory(owner)
        target = registry.root / owner
        locations = installed.get(owner, [])
        if development_native_package(owner) is not None:
            result = 'using development package'
        elif not (source / 'plugin.json').is_file():
            result = 'distribution unavailable'
        elif locations and locations != [target]:
            result = 'skipped: noncanonical installation'
        elif source.resolve() == target.resolve() or (frozen and source.parent == official) or (
                source.parent == official and not target.exists() and
                not target.with_name('.bundled-upgrade-' + target.name).exists()):
            result = 'using shipped package'
        elif (not target.exists() and owner in settings and
              not target.with_name('.bundled-upgrade-' + target.name).exists()):
            result = 'skipped: previously configured package absent'
        else:
            result = sync_official_bundle(source, target, owner, verified=verified)
        active = native_package_directory(owner, profile=registry.config_dir)
        if (active / 'plugin.json').is_file():
            registry.bundled[owner] = active / 'plugin.json'
        fields = {}
        try:
            manifest = _object(active / 'plugin.json')
            fields['version'] = manifest['version']
            module = manifest['entrypoint'].split(':')[0]
            if not module.isidentifier():
                raise ValueError('unexpected host module')
            binary = next(active / (module + ext) for ext in EXTENSION_SUFFIXES
                          if (active / (module + ext)).is_file())
            fields.update(binary=binary.name, resolved_sha256=verified.get(binary) or _file_hash(binary))
            receipt = _object(active / 'build-info.json')
            if (receipt.get('binary') != binary.name or
                    receipt.get('binary_sha256') != fields['resolved_sha256']):
                fields['fingerprint_status'] = 'build receipt mismatch'
        except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
            fields['fingerprint_status'] = 'unverified'
        diagnostics.emit('plugins', 'plugin.bundle.resolved', plugin_id=owner,
                         directory=native_package_label(active, registry.config_dir),
                         result=result, **fields)


def seed(registry, configuration):
    from .source_packages import default_profile, official_root
    from .feature_packages import NATIVE_PLUGIN_IDS
    defaults = default_profile()['preinstalled']
    snapshot = configuration.snapshot()
    original = snapshot['values'].get('plugins', {})
    plugins = deepcopy(original)
    for owner in NATIVE_PLUGIN_IDS:
        manifest = official_root() / owner / 'plugin.json'
        if manifest.is_file():
            registry.bundled[owner] = manifest
    if registry.use_profile_bundles:
        _prepare_official_packages(registry, plugins)
    installed = {}
    for item in registry.discover(force=True):
        installed.setdefault(item.id, []).append(item)
    registry.bundled_updates.clear()
    for owner, enabled_by_default in defaults.items():
        bundle = official_root() / owner
        if owner in GAME_TOOL_PLUGIN_IDS and (bundle / 'plugin.json').is_file():
            updated = _seed_game_tool(registry, bundle, owner, installed.get(owner, []), plugins.get(owner))
            if updated is not None:
                plugins[owner] = updated
        elif (owner in installed or owner in registry.bundled) and (
                owner not in plugins or owner in REQUIRED_PLUGINS and not plugins[owner].get('enabled')):
            plugins[owner] = {**plugins.get(owner, {}), 'enabled': enabled_by_default}
    if plugins != original:
        configuration.commit({'plugins':plugins}, expected_revision=snapshot['revision'])


def migrate_game_tools(values):
    """Compatibility only: new tools never read or write the retired fields."""
    renpy, rpgm = 'renpylens-tools.renpy', 'renpylens-tools.rpgmaker'
    plugins = values.setdefault('plugins', {})
    settings = plugins.setdefault(renpy, {'enabled':False, 'installation':'pending'}).setdefault('settings', {})
    if not settings.get('_legacy_migrated'):
        games = settings.setdefault('games', {})
        for key, options in values.get('renpy_tools_games', {}).items():
            games.setdefault(key, deepcopy(options))
        settings['_legacy_migrated'] = True
    old_games, old_features = values.get('rpgmaker_qol_games',{}), values.get('rpgmaker_qol_features',{})
    settings = plugins.setdefault(rpgm, {'enabled':False, 'installation':'pending'}).setdefault('settings', {})
    if not settings.get('_legacy_migrated'):
        features = ('textSpeed','messageOpacity','autoAdvance','dialogueRollback','saveAnywhere','moveSpeed','through','encounters','battleVictory')
        games = {key:{'enabled':bool(old_games.get(key)), 'features':{
            name:bool(old_features[key].get(name,False)) if key in old_features else name in ('textSpeed','moveSpeed','through','encounters','battleVictory')
            for name in features}} for key in set(old_games)|set(old_features)}
        saved = settings.setdefault('games', {})
        for key, options in games.items(): saved.setdefault(key, options)
        settings['_legacy_migrated'] = True
    migrate_game_shortcuts(values)
    for key in ('plugin_service_bindings','plugin_pending_bindings'):
        bindings = values.get(key)
        if isinstance(bindings,dict) and bindings.get('renpy.tools') == 'renpylens.renpy_tools':
            bindings.pop('renpy.tools')


def migrate_game_shortcuts(values):
    shortcuts = values.get('shortcuts', {})
    for name in ('dialogue_rollback','save_anywhere','move_speed','through','encounters','battle_victory'):
        old = 'rpgmaker_'+name
        if old in shortcuts: shortcuts.setdefault('plugin:renpylens-tools.rpgmaker:'+name,shortcuts[old])
