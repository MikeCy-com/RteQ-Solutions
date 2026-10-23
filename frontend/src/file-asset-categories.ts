const CATEGORIES_BY_ROLE:Record<string,string[]>={
 input:['original','supporting_attachment','diagnostic_report'],
 output:['working_version','return_file'],
};

export function fileCategoriesForRole(role:string){
 return CATEGORIES_BY_ROLE[role]||[];
}

export function defaultFileAssetCategory(role:string){
 return role==='output'?'return_file':'original';
}

export function categoryForFileAsset(asset:{role?:string;category?:string}){
 return asset.category||defaultFileAssetCategory(asset.role||'input');
}

export function isReturnFileAsset(asset:{role?:string;category?:string}){
 return asset.role==='output'&&categoryForFileAsset(asset)==='return_file';
}

